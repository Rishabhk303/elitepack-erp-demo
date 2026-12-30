# Elite Pack Order Portal (demo)

A local starter project for an internal packaging order portal. It uses Django for the web app, PostgreSQL for data, and Docker Compose to run both together.

## Start it

1. Make sure Docker Desktop is open and says **Engine running**.
2. Open PowerShell in this project folder.
3. Run:

   ```powershell
   docker compose up --build
   ```

4. Open <http://localhost:8000>.

The first run downloads the Python and PostgreSQL images and can take a few minutes. Django applies any new database migrations each time the web service starts, so the orders table is created for you.

## The home page

<http://localhost:8000> shows four cards, worked out fresh each time the page opens:

| Card | What it shows |
| --- | --- |
| Orders that need planning | Confirmed orders ready to plan, confirmed orders that cannot be planned yet, and drafts |
| Raw-material shortages | What is short if every order that is ready to plan is made, after using finished goods and WIP |
| Work in progress (WIP) by stage | Half-finished bags at each stage, for all products together |
| Finished goods | Completed bags in stock, by product variant |

Shortages use the same rules as the MRP page with everything ticked. A planned order stays in the count, because plans are not saved. The figures include illustrative sample stock and BOMs.

The menu at the top highlights the section you are in. Receipts, vendors and stock changes are part of **Inventory**.

## Try order entry

1. Open <http://localhost:8000> and choose **Enter a new order** (or go straight to <http://localhost:8000/orders/new/>).
2. Fill in the form with made-up details, for example:

   | Box | Example |
   | --- | --- |
   | Customer / company name | Sample Retail Co |
   | Date received | Today (already filled in) |
   | Due date | Any later date |
   | Product name | Paper carry bag |
   | Quantity and unit | 5000, Pieces |
   | Product specifications | Brown kraft, 120 gsm, twisted handle |
   | Order status | Draft |

3. Choose **Save order**. The order list opens with your new order at the top.
4. To see the checks working, enter another order with a due date earlier than the date received. The form explains the problem and does not save.

The order list is at <http://localhost:8000/orders/>. It shows the customer, product, quantity, due date and status. Orders are stored in PostgreSQL and are still there after a restart.

## Try products, materials and BOMs

A bill of materials (BOM) is the list of materials needed to make **one unit** of a product.

If the app was already running when these pages were added, apply the new migration once, in a second PowerShell window in this folder. A normal start does this for you.

```powershell
docker compose exec web python manage.py migrate
```

**Optional demo data.** This adds 2 products, 4 materials and 2 BOMs, all with item codes starting `DEMO-`. The quantities are invented and are not real recipes. It does not change existing records.

```powershell
docker compose exec web python manage.py load_demo_items
```

**Or enter your own made-up items:**

1. Open **Materials** (<http://localhost:8000/materials/>) and add two materials, for example `RM-001`, Sample paper, Kilograms and `RM-002`, Sample handle, Pieces.
2. Open **Products** (<http://localhost:8000/products/>) and add a product, for example `FG-001`, Sample bag, Pieces.
3. Next to the product, choose **Create BOM**.
4. Choose a material and enter the quantity for one product. Choose **Add another material** for each extra line.
5. Choose **Save BOM**. The page shows each material's name, item code, quantity per product and unit.
6. To change it later, choose **Edit BOM**. Tick **Remove this material** to take a line out when you save.

**BOMs** (<http://localhost:8000/boms/>) lists every product and whether it has a BOM.

### Product sizes and demo prices

The product catalog supports a separate item code for each size, an editable illustrative INR price per unit, and archive/restore actions. Archiving hides a product from active products while preserving its BOM and history.

To add the sample catalog (four bag families, each with Small, Medium and Large variants), run:

```powershell
docker compose exec web python manage.py load_demo_catalog
```

This command is safe to run again: it leaves existing item codes unchanged. The sample prices are invented for the demo only and are not market prices or customer quotes. Open <http://localhost:8000/products/> to review, edit or archive variants. Use **Show archived products** to restore one.

### Material details and sample BOMs

Each material has a type (paper, ink, glue, handle or other). Choosing the type shows only the boxes that apply: GSM, roll size and colour for paper, colour for ink, type for glue, style for handles. All of these are optional. Materials can be edited, archived and restored.

To add 11 sample materials and a sample BOM for each of the 12 catalog variants, run:

```powershell
docker compose exec web python manage.py load_demo_boms
```

Run `load_demo_catalog` first if the catalog products are not there yet. The command is safe to run again: it never changes an existing material or BOM.

> **Illustrative sample data.** The values below, and every quantity in the sample BOMs, are demo assumptions. They are not real factory specifications or recommendations.

| Product family | Small | Medium | Large |
| --- | --- | --- | --- |
| V-bottom vegetable bag | 45 GSM | 45 GSM | 45 GSM |
| Grocery carry bag | 70 GSM, twisted handles | 80 GSM, twisted handles | 100 GSM, flat handles |
| Apparel mailer bag | 90 GSM | 100 GSM | 120 GSM |
| Takeaway burger bag | 60 GSM | 70 GSM | 80 GSM |

Quantities are for **one bag**: paper in kilograms, ink and glue in grams, handles in pieces (2 for each carry bag).

To view or change a BOM, open **BOMs** and choose **View** or **Edit** beside the variant. Each line also records the production step where the material is used: cutting and forming, printing, gluing and finishing, or attaching handles. Material planning (MRP) uses this to work out what half-finished bags still require.

A "Sample" label shows wherever a material or BOM is marked as illustrative. Untick the box on its edit page if you replace the values with your own.

## Try vendors and inventory

To add sample vendors, receipts and stock, run:

```powershell
docker compose exec web python manage.py load_demo_inventory
```

Run `load_demo_catalog` and `load_demo_boms` first if you have not already. The command is safe to run again: an item that already has stock history is skipped.

> **Illustrative sample data.** Every vendor, date, price, roll size and quantity this adds is invented. None of it is a market price, a supplier quote or a real factory figure.

Open **Inventory** (<http://localhost:8000/inventory/>). It has three separate sections:

| Section | What it holds |
| --- | --- |
| Raw materials | Paper, ink, glue and handles |
| Work in progress (WIP) | Half-finished bags, by product variant and stage |
| Finished goods | Completed bags, by exact product variant |

The WIP stages are: cut or formed but not printed; printed with glue/finishing pending; and carry bag awaiting handles. The handle type shown comes from the product's BOM.

**Ways to change stock**

- **Receive material:** a delivery from a vendor, with its date, lot, quantity and price. The total cost is quantity x price.
- **Record production:** moves bags to a later stage. It takes the materials for the steps in between out of stock using the BOM, and adds the bags at the new stage.
- **Record a stock change:** a first count (opening stock), stock taken out, or an adjustment. Adjustments need a reason.

**Rules**

- A balance is always the sum of its movements. There is no separate balance that could disagree.
- Movements and receipts are permanent. Correct a mistake with an adjustment.
- Stock cannot go below zero.
- Each item is stocked in one unit, which is locked once it has stock history.
- Archiving a material, product or vendor keeps its history. Archived items with stock still appear in Inventory.

**Paper rolls and kilograms.** Sample paper is stocked in kilograms to match the BOMs. On a receipt, enter the number of rolls and leave the quantity blank to calculate it:

> kg = width (m) x length (m) x GSM / 1,000 x number of rolls

For example, 6 rolls of 45 GSM paper, 1,000 mm wide and 1,000 m long, is 1 x 1,000 x 45 / 1,000 x 6 = 270 kg. If you enter a weighed quantity as well, stock uses your figure and the receipt also shows the calculated one. No other unit is converted automatically.

The portal checks that:

- an item code is used only once across products and materials (capital and small letters count as the same);
- every BOM has at least one material, and each material appears once;
- every quantity is more than zero;
- a product is not used as its own material (a material with the same item code or name is refused);
- a material's unit cannot be changed once a BOM uses it or it has stock history.

## Try material planning (MRP)

MRP works out which raw materials the confirmed orders need, and what is short.

**First, get an order ready**

1. Open **Orders** and choose **Edit** beside an order, or enter a new one.
2. Choose a **Product variant**. The typed product name stays as it is.
3. Make the order's unit match the unit in brackets beside the variant. The sample products are all counted in pieces.
4. Set the status to **Confirmed** and choose **Save order**.

**Then plan it**

1. Open **MRP** (<http://localhost:8000/mrp/>).
2. Tick the orders to plan, and the half-finished bags (WIP) to count. Everything starts ticked.
3. Choose **Calculate plan**. Change the ticks and choose **Calculate again** to compare.

**How it is calculated**

- Each order uses finished goods of exactly the same variant first, then ticked WIP (most advanced stage first), then new bags. Orders with the earliest due date get stock first, and no stock is used twice.
- New bags need every material in the BOM. WIP needs only the materials for its remaining steps.
- **Gross demand** is for the full order quantities. **Net demand** is what is left after finished goods and WIP.
- Shortage = net demand - available raw material. The suggested purchase is the shortage, rounded up for items bought whole, such as pieces. It does not allow for waste, minimum orders or full rolls.
- WIP is shown for information only if its BOM has a material with no production step.
- Confirmed orders with no linked product, no BOM or a different unit are listed with the reason. Units are never converted.

Plans are not saved. They do not reserve or change stock, and they do not create purchase orders.

> **Illustrative sample data.** Plans use the invented sample BOMs and stock, so the results are not real factory requirements or purchase advice.

## Run the automated checks (optional)

While the app is running, open a second PowerShell window in this folder and run:

```powershell
docker compose exec web python manage.py test
```

The checks use a temporary database, so your saved orders are not touched.

## Stop it

Press `Ctrl+C` in the PowerShell window, then run:

```powershell
docker compose down
```

The PostgreSQL demo data is kept in a Docker volume. To stop the app and remove that volume and its data, run `docker compose down -v`.

## Current scope

The portal has a home page summary, manual order entry (one product per order), an order list, products, materials, one BOM per product, vendors, receipts, inventory and material planning (MRP). Products and materials can be edited and archived/restored; BOMs and orders can be edited. Orders cannot be deleted in the portal. Customer reference, specifications, artwork reference and notes are saved with an order but not shown in the list.

Orders keep a typed product name and can also be linked to a product variant. Older orders are not linked automatically. The portal does not include purchase orders, dispatch, sign-in, accounting, GST or n8n. There is no sign-in, so use it only on your own computer and only with made-up orders. The database credentials and Django secret key are for local demo use only.
