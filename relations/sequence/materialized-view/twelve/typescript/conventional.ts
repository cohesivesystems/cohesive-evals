import type { Change, Store } from "./store.js";

export function search(store: Store) {
  return {
    async backfill() {
      const { id, last_root } = await store.start();
      let cursor = last_root;
      while (true) {
        const ids = await store.scan(cursor);
        if (!ids.length) break;
        await store.checkpoint(id, ids);
        cursor = ids.at(-1)!;
      }
      await store.publish(id);
    },
    apply(change: Change) {
      return store.transaction(async () => {
        const scope = await store.published();
        for await (const ids of store.owners(change)) await store.replace(scope, ids);
      });
    }
  };
}
