# Roadmap

| Phase | Status |
| --- | --- |
| Orders, products, materials, BOMs, prices, archive/restore | Done |
| 1. Product specifications and sample BOMs (migration `0004`) | Done |
| 2. Vendors and inventory (migration `0005`) | Done |
| 3. MRP (migration `0006`) | Built, waiting for the user's review |
| 4. Home page summary and navigation | After Phase 3 is reviewed |

State on 30 December 2026: Phase 2 and its sample stock are live in the local database. It holds 12 products, 11 materials, 12 BOMs and one Draft order (customer "a", product "af", 11 boxes).

## Phase 3: MRP

### Order changes needed first

- Add an optional link from `Order` to `Product`, in a migration that only adds. Keep `product_name` as typed. Do not match or remap old orders automatically: the user links them.
- Add order editing. Today a Draft can never become Confirmed, so MRP would have nothing to plan.
- Let new orders choose a product variant.

### Planning page

Plan the confirmed orders the user selects. Calculate live each time and do not save runs.

- Gross material demand is the order quantity multiplied by each BOM line's quantity per unit, added up for the same material across orders.
- Show for each material: gross demand, available stock, shortage and a clearly labelled suggested purchase quantity, all in the material's own unit.
- Show which orders and product variants created each demand.
- Finished goods reduce demand only for exactly the same product variant.
- List every order that cannot be planned, with the reason: no linked product, no BOM, or a unit that does not match the product. Never guess a conversion.
- Calculating a plan must not create purchase orders or change stock.

### WIP (decided by the user)

- Existing WIP **reduces demand** by default.
- Show it on the page as already available, by product and stage, with its quantity.
- Let the user include or leave out each WIP item, so full new purchases can still be planned when WIP exists.
- A WIP bag already contains the materials for its finished steps and still needs those for its remaining steps. Subtract only the materials already used.
- If any BOM line for that product has no production step, the remaining materials are unknown. Show that WIP for information only, say why, and do not subtract it.

### Suggested approach

For each product variant, cover demand first with finished goods, then with included WIP (most advanced stage first), then with new bags. New bags need the full BOM. WIP bags need only the remaining steps. Do not use the same stock for two orders. Show gross and net demand separately so the savings are visible.

## Phase 4: home page and navigation

- Clear navigation for Products, BOMs, Inventory and MRP.
- Home page cards for raw-material shortages, WIP by stage, finished goods, and orders that need planning.
- Keep the existing order and home pages working.
