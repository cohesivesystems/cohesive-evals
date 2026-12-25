//! Closed-loop driver for the pinned G0 inventory transition. One pool per arm.
use cohesive_host::{PostgresApplication, PostgresDeployment};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::{env, fs, sync::Arc, time::Instant};
use tokio::sync::Barrier;

#[derive(Deserialize)]
struct Trial {
    workers: usize,
    keys: usize,
    warmup: usize,
    count: usize,
    max_attempts: usize,
}

#[derive(Serialize)]
struct Sample {
    id: String,
    attempts: usize,
    latency_ns: u128,
    decision: Value,
}

// Every retry keeps the same occurrence, input and key. The pinned public
// adapter returns a String. Unknown failures must never count as conflicts.
async fn reserve(
    pg: &PostgresApplication,
    key: &str,
    id: String,
    limit: usize,
) -> Result<Sample, String> {
    let start = Instant::now();
    for attempts in 1..=limit {
        match pg
            .command_once(&id, "reserve", key, json!({"quantity":1}))
            .await
        {
            Ok(Some(decision)) => {
                return Ok(Sample {
                    id,
                    attempts,
                    latency_ns: start.elapsed().as_nanos(),
                    decision,
                });
            }
            Err(reason) if reason == "entity version conflict" => continue,
            Err(reason) => return Err(format!("{id}: {reason}")),
            Ok(None) => return Err(format!("{id}: missing inventory")),
        }
    }
    Err(format!("{id}: exhausted {limit} attempts"))
}

async fn phase(
    pg: Arc<PostgresApplication>,
    trial: &Trial,
    label: &'static str,
    count: usize,
) -> Result<(u128, Vec<Sample>), String> {
    let barrier = Arc::new(Barrier::new(trial.workers + 1));
    let mut tasks = Vec::new();
    for worker in 0..trial.workers {
        let key = format!("sku{}", worker % trial.keys);
        let calls = count / trial.workers;
        let limit = trial.max_attempts;
        let gate = barrier.clone();
        let pg = pg.clone();
        tasks.push(tokio::spawn(async move {
            let mut rows = Vec::with_capacity(calls);
            gate.wait().await;
            for index in 0..calls {
                let id = format!("{label}-{worker}-{index}");
                rows.push(reserve(&pg, &key, id, limit).await?);
            }
            Ok::<_, String>(rows)
        }));
    }
    let start = Instant::now();
    barrier.wait().await;
    let mut batches = Vec::new();
    for task in tasks {
        batches.push(task.await.map_err(|e| e.to_string())??);
    }
    let elapsed = start.elapsed().as_nanos();
    Ok((elapsed, batches.into_iter().flatten().collect()))
}

#[tokio::main(worker_threads = 4)]
async fn main() -> Result<(), String> {
    let trial: Trial = serde_json::from_reader(std::io::stdin()).map_err(|e| e.to_string())?;
    let artifact =
        fs::read(env::args().nth(1).expect("deployment path")).map_err(|e| e.to_string())?;
    let url = env::var("COHESIVE_POSTGRES_URL").expect("disposable database");
    let pg = Arc::new(PostgresDeployment::load(&artifact)?.connect(&url)?);
    let stock = trial.count + trial.warmup + 100;
    let seeds = (0..6)
        .map(|i| {
            let sku = format!("sku{i}");
            let row = json!({"sku":sku, "partition":pg.partition(), "available":stock});
            ("stock", sku, row)
        })
        .collect();
    pg.initialize(seeds).await?;
    pg.verify().await?;
    let (_, warm) = phase(pg.clone(), &trial, "warm", trial.warmup).await?;
    let (elapsed_ns, rows) = phase(pg, &trial, "run", trial.count).await?;
    println!(
        "{}",
        json!({"warm": warm, "rows":rows, "elapsed_ns":elapsed_ns})
    );
    Ok(())
}
