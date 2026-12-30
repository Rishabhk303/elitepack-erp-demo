# Elite Pack order portal

Student demo of an ERP-style portal for a packaging manufacturer. Django 5.2, PostgreSQL 16 and Docker Compose, with server-rendered templates and one stylesheet. The user is not a professional developer: explain things plainly and give exact steps.

The remaining work is in `ROADMAP.md`. Read it before starting a phase. `README.md` is the user guide.

## Rules from the user

- Work on one phase at a time, then stop and wait for review.
- **Never delete or reset the database or its Docker volume.** Never run `docker compose down -v`, `docker volume rm`, `docker volume prune` or `manage.py flush`, or drop tables. Existing orders, products, materials, BOMs and stock must survive every change.
- Keep the current stack. Do not rebuild the project or replace working pages.
- For every model change: run `makemigrations`, read the migration and check that it matches the change, run `migrate`, then tell the user its name and whether it was applied. Make no migration for layout or CSS changes. If a migration fails, explain why and fix it without removing data.
- Everything invented (vendors, prices, dates, stock, GSM, BOM and production quantities) must be visibly labelled illustrative sample data. Never present it as a real specification, market price or quote.
- Seed commands must be safe to run again and must never overwrite existing records.
- Check pages by opening them. Do not add or run automated tests unless the user asks.
- Update `README.md` in each phase, and finish with a summary of changed files, migrations and assumptions.
- Keep the extra `DEMO-` products and their `load_demo_items` command.
- "Dashboard" means the home page.
- Out of scope unless asked: sign-in, accounting, GST, n8n, real purchase orders.

## Commands

Run from this folder with Docker Desktop open. The project folder is mounted into the container, so edits and new migrations appear on both sides.

```
docker compose up --build -d
docker compose restart web          # also runs migrate
docker compose logs --tail 50 web
docker compose exec web python manage.py makemigrations portal --name short_name
docker compose exec web python manage.py migrate
docker compose exec web python manage.py showmigrations portal
docker compose exec web python manage.py check
```

Seed order: `load_demo_catalog`, `load_demo_boms`, `load_demo_inventory`. `load_demo_items` is optional.

The site is at http://localhost:8000. If a page 404s or errors after an edit, restart `web`: the auto-reloader can miss changes on Windows, and new code fails until its migration is applied.

## Code map

- `portal/models.py`: all models.
- `portal/inventory.py`: every stock rule. **Change stock only through `post()`, `receive()` and `record_production()`.** They lock rows and refuse negative balances.
- `portal/views.py`: home, orders, products, materials, BOMs. `portal/inventory_views.py`: stock, receipts, vendors.
- `portal/mrp.py`: planning rules, read-only. `portal/mrp_views.py`: the MRP page. Choices are kept in the page address; plans are never saved.
- The home page cards reuse `mrp.py`, so they match the MRP page with everything ticked. `base.html` highlights the menu item by URL name: add new pages to its rules.
- `portal/forms.py`: all forms. `config/urls.py`: all routes.
- `templates/portal/`: pages. `item_form.html` is the material form, `stock_form.html` is shared by the stock and vendor forms, and `_sample_notice.html` is the sample-data banner.

## Things to know

- Balances are always the sum of `StockMovement` rows and are never stored. Movements, receipts and production records are permanent; corrections are adjustments with a reason.
- Paper is stocked in kg to match the BOMs. The only conversion is rolls to kg on receipts.
- `BOMLine.production_step` says when a material is used. `inventory.steps_between()` gives the steps between two stages, which tells you what a WIP bag still needs. BOMs made by `load_demo_items` have no steps set.
- A material's unit locks once a BOM or stock uses it. A product's unit locks once it has stock.
- `Order.product_name` is typed text. `Order.product` is an optional link that the user sets; never match old orders automatically. `Order` counts "pieces" where `Product` uses "pcs", and has units such as boxes with no conversion to pieces.
- On phones, tables become cards using each cell's `data-label`. Wrap mixed content in a cell in one `<div>`.
- `compose.yaml` and `settings.py` allow the LAN address 10.81.0.70. The user added it, so leave it. There is no sign-in, so anyone who can reach that address can change data.
- `portal/tests.py` has not been run since the Phase 1 changes.
