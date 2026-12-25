//! Keep the bound SDK session alive between measured calls. The fixture
//! owns barriers and verification. No application fields enter this worker.
use cohesive_host::BackfillPlan;
use std::io::{self, BufRead, Write};

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [artifact, name, page] = args.as_slice() else {
        return Err("expected artifact, view and page size".into());
    };
    let plan = BackfillPlan::load(&std::fs::read(artifact)?)?;
    let page = page.parse()?;
    let resource = |domain: &str| std::env::var(format!("COHESIVE_RESOURCE_{domain}"));
    let sql = resource(plan.domain())?;
    let lookups = plan
        .lookup_domains()
        .map(|domain| resource(domain).map(|url| (domain.to_owned(), url)))
        .collect::<Result<_, _>>()?;
    plan.initialize(&sql).await?;
    let mut session = plan.session(&lookups, &sql, name, page).await?;
    let result = async {
        println!("ready");
        io::stdout().flush()?;
        for line in io::stdin().lock().lines() {
            let command = line?;
            if command == "build" {
                session.rebuild().await?;
            } else {
                session.apply_change(command.as_bytes()).await?;
            }
            println!("ok");
            io::stdout().flush()?;
        }
        Ok(())
    }
    .await;
    session.close().await;
    result
}
