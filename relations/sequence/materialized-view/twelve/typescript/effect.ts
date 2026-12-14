import { Context, Effect } from "effect";
import type { Change, Store } from "./store.js";

class Database extends Context.Service<Database, Store>()("LoadSearch/Database") {}

// Preserve PostgreSQL errors, including the scorer's injected SQLSTATE.
async function execute<A>(store: Store, task: Effect.Effect<A, unknown, Database>) {
  const result = await Effect.runPromise(task.pipe(Effect.provideService(Database, store), Effect.result));
  if (result._tag === "Failure") throw result.failure;
  return result.success;
}

const attempt = <A>(work: () => Promise<A>) => Effect.tryPromise({ try: work, catch: error => error });

const rebuild = Effect.gen(function* () {
  const db = yield* Database;
  const { id, last_root } = yield* attempt(() => db.start());
  let cursor = last_root;
  while (true) {
    const ids = yield* attempt(() => db.scan(cursor));
    if (!ids.length) break;
    yield* attempt(() => db.checkpoint(id, ids));
    cursor = ids.at(-1)!;
  }
  yield* attempt(() => db.publish(id));
});

const refresh = (change: Change) => Effect.gen(function* () {
  const db = yield* Database;
  const scope = yield* attempt(() => db.published());
  const pages = db.owners(change);
  while (true) {
    const page = yield* attempt(() => pages.next());
    if (page.done) return;
    yield* attempt(() => db.replace(scope, page.value));
  }
});

export function search(store: Store) {
  return {
    backfill: () => execute(store, rebuild),
    apply: (change: Change) => store.transaction(() => execute(store, refresh(change)))
  };
}
