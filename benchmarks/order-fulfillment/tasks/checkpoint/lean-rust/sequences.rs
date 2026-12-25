//! Run independent command sequences against the offline orders projection.
//! Inputs supply the initial row and method arguments. No expected states
//! or acceptance rules are compiled into this driver.
use cohesive_host::MemoryCommands;
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
struct Batch {
    initial: Value,
    sequences: Vec<Vec<(String, Value)>>,
}

#[tokio::main]
async fn main() -> Result<(), String> {
    let artifact = std::env::args()
        .nth(1)
        .ok_or("expected offline application")?;
    let bytes = std::fs::read(artifact).map_err(|e| e.to_string())?;
    let batch: Batch = serde_json::from_reader(std::io::stdin()).map_err(|e| e.to_string())?;
    let id = batch.initial["id"].as_str().ok_or("missing order ID")?;
    let mut traces = Vec::new();
    for sequence in batch.sequences {
        let store =
            MemoryCommands::prepare(&bytes, vec![("order", id.into(), batch.initial.clone())])?;
        let mut trace = Vec::new();
        for (index, (method, input)) in sequence.into_iter().enumerate() {
            let d = store
                .command_once(&format!("step-{index}"), &method, id, input)
                .await?
                .ok_or("missing order")?;
            let row = &d["after"];
            trace.push(json!({"Accepted": d["applied"], "Status": row["status"],
                              "Id": row["id"], "Hold": row["held"], "Remaining": row["remaining"]}));
        }
        traces.push(trace);
    }
    println!("{}", json!(traces));
    Ok(())
}
