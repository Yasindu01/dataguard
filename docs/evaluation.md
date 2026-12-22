# Evaluation on public data

DataGuard 1.0.0 with ontology 0.6.0, measured on 20 December 2026 on one laptop (Intel Core i7-13620H,
16 GB of memory, Windows 11, Python 3.11). Each assessment ran alone.

## Datasets

| Dataset | Content | Size | Licence |
|---|---|---|---|
| [Brazilian E-Commerce by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) | orders, order items, customers and payments of 2016–2018 (four of its nine files) | 99,441 orders, 112,650 items, 99,441 customer rows, 103,886 payments | CC BY-NC-SA 4.0 |
| [Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) (D. Chen, UCI, [doi 10.24432/C5BW33](https://doi.org/10.24432/C5BW33)) | invoices of a British online shop, 2010–2011, in one file | 541,909 lines, 25,900 invoices | CC BY 4.0 |

The data is not part of this repository.

## Method

1. A reference mapping was written for each dataset from the meaning of its columns, not from the proposals:
   [`tests/fixtures/ground_truth/`](../tests/fixtures/ground_truth/). A column stays unmapped when the
   ontology has no concept for it. A first proposal had already been seen at that time.
2. DataGuard proposes a mapping, with TF-IDF only and then with a language model
   (`gemini-3.5-flash-lite`). A column is correct when its class and property, or its link, are the same as
   in the reference mapping. A column that should stay unmapped is correct only if it does.
3. The data is assessed with the reference mapping. No setting of the assessment was changed for these
   datasets. One setting of the matching was changed after the first results (see below).
4. The violation counts were compared with the same counts made directly with pandas.

## Matching accuracy

The matching was measured twice: with version 1.0.0 on 20 December 2026, and again on 21 December 2026
after the link direction was changed (see below).

| Dataset | Model | All columns, before → now | Columns with a concept | Marked "needs review" | Wrong and **not** marked |
|---|---|---|---|---|---|
| Olist | none | 10 → **14** of 25 | 6 → 9 of 15 | 14 → 16 | 5 → **2** |
| Olist | Gemini | 11 → **15** of 25 | 6 → 9 of 15 | 16 → 17 | 5 → **0** |
| Online Retail | none | 5 → **6** of 8 | 5 → 5 of 7 | 6 → 6 | 0 → 0 |
| Online Retail | Gemini | 7 → 7 of 8 | 6 → 6 of 7 | 2 → 2 | 0 → 0 |

### What was wrong with Olist

DataGuard says that file A points to file B when the values of a column of A are found in a key column of B.
In Olist this was true in both directions: every order has its own `customer_id`, and 97% of the orders have
a single payment, so `order_id` also looked like a key of the payments file. Files then pointed to each other
in circles, and a file may not have the main class of a file it points to. The payments file took the class
Order, and **all five key columns were wrong with a confidence of 100% and no review mark**.

### What changed

1. **Direction by cardinality.** When two key columns contain each other's values, the one whose values
   repeat more is the "many" side and points to the other one. Payments repeat 3% of the order numbers, so
   the payments file points to the orders file, not the other way round.
2. **A foreign key is not a key.** A column that points to another file holds that file's numbers, so no
   other file may point to it. The items file now points to the orders, not to the payments.
3. **One-to-one links go to a person.** When both columns are unique, as orders and customers are, the data
   cannot tell the direction. The ontology chooses it (the link starts at the class that is the domain of the
   property, `Order customer Person`), and both columns are marked for review with a reason the Analyst can read.
4. **A link is only as certain as its main classes.** Its confidence is now the share of values found, times
   the class confidence of the weaker of its two files. The class confidence is 1 − (total of the second-best
   main class ÷ total of the best). When another class comes close, the link is marked for review.
5. **Minimum score 0.10 → 0.15.** A candidate needs a score of at least 0.15. This value was chosen after
   looking at these results: 0.15 gave one more correct column in each dataset and changed nothing on the
   example files, while 0.20 lost three columns of the dirty example file. **Without the model, one of the four
   new correct Olist columns and the new correct Online Retail column come from this change, so they are not
   an independent result.** The other three come from changes 1 to 4. With the model, all four new correct
   Olist columns come from changes 1 to 4 (15 of 25 with both minimum scores).

### What is still wrong

- **Customers.** The customers file is given the class OrderItem instead of Person, because its columns
  (`customer_id`, `customer_unique_id`, a postcode, a city) match the general `schema:identifier` of every
  class equally. Its link is marked as one-to-one, and its columns are marked for review.
- **Payments.** The payments file is also given the class OrderItem. The ontology has a class for the
  payment *method*, identified by its name, but none for a single payment. Its link to the orders is now
  marked for review (the class confidence is 0.40). Without the model, `payment_type` and `payment_value`
  stay wrong **without** a mark: they are not keys, and their own names match well enough
  (`payment_value` looks like `freight value`).
- **Single columns** with a weak name match: `order_item_id` (quantity or unmapped), `seller_id` and
  `customer_zip_code_prefix` (identifier, which every class may use), `shipping_limit_date` (delivered date).
  All are marked for review.
- **More review marks.** Some correct links are now marked too, when one of the two main classes was a close
  choice (the orders file has a class confidence of 0.45). This is the price of never showing an uncertain
  link as certain.

On Online Retail, `Country` is now unmapped, as it should be (it was a weak match just above 0.10).
`StockCode` is wrong without the model and correct with it. `Description` is wrong in all runs: the ontology
has only the general `schema:name` for a product name, and no synonym such as "description".

## What DataGuard found

### Olist

| Rule | Checked | Problems | What it means |
|---|---|---|---|
| C10: delivery on time | 99,441 | 7,827 | delivered after the estimated date |
| C3: at least one item | 99,441 | 775 | orders without items: 603 are "unavailable" and 164 "canceled" |
| C1, C2, C4, C5, C7, C8, C11, C12 | all | 0 | |
| C6: quantity, C9: currency | – | not measured | the files have no such column |

**1,292 of the 7,827 late deliveries arrived on the estimated day itself.** Olist writes that day as midnight,
and the rule compares the exact times. Counted by day, 6,535 deliveries are late.

### Online Retail

| Rule | Checked | Problems | What it means |
|---|---|---|---|
| C6: quantity of at least one | 541,909 | 10,624 | 9,288 are lines of cancelled invoices (number starts with "C"); 1,336 are stock corrections, with notes such as "damaged" and "check" |
| C2: one customer | 25,900 | 3,710 | invoices without a customer number (135,080 lines) |
| C5: positive unit price | 541,909 | 2,517 | 2,515 prices of zero and 2 negative prices |
| C1: one order date | 25,900 | 43 | lines of one invoice with two different times |
| C3, C4, C8 | all | 0 | |
| C7, C9–C12 | – | not measured | no delivery dates and no currency |

Every count above is the same as the count made with pandas.

### Scores and verdicts

| | Olist | Online Retail |
|---|---|---|
| Overall score | 98.4% | 98.1% |
| Accuracy | 100.0% | 99.2% |
| Completeness | 99.7% | 95.2% |
| Consistency | 100.0% | not measured |
| Currentness | 92.1% | not measured |
| Uniqueness | 100.0% | 100.0% |
| Delivery performance analysis | **WARN** (C10) | **NOT ASSESSABLE** (no delivery dates) |
| Revenue reporting | **NOT ASSESSABLE** (no quantity, no currency) | **NOT ASSESSABLE** (no currency) |
| Coverage | orders with customers, deliveries, status, items and payment methods; no sellers | orders with customers and items; no deliveries, status, payment methods or sellers |

## Time

The target is 60 seconds for 10,000 orders. Times are in seconds, without reading the files
(about one second).

| Data | Rows | Lift | Infer | Validate | Scores and report | **Total** | Peak memory |
|---|---|---|---|---|---|---|---|
| Generated, 10,000 orders | 29,961 | 5.9 | 17.5 | 7.5 | 1.1 | **32.0** | not measured |
| Olist, 10,000 random orders | 41,757 | 4.5 | 1.0 | 5.8 | 0.9 | **12.2** | 1.7 GB |
| Online Retail, 10,000 random invoices | 210,297 | 37.9 | 0.2 | 19.3 | 4.8 | **62.2** | 3.5 GB |
| Olist, full | 415,418 | 44.0 | 9.4 | 57.0 | 8.7 | **119.3** | 5.4 GB |
| Online Retail, full | 541,909 | 98.8 | 0.2 | 49.3 | 12.5 | **161.1** | 6.7 GB |

- The generated orders and Olist meet the target. An automatic test checks the generated orders on every push.
- **The Online Retail sample misses the target: 62.2 seconds.** The target was defined per order, for
  orders of a few lines, as the generated ones have (3 rows per order). An Online Retail invoice has 21 lines
  on average, so 10,000 invoices are 210,297 rows, seven times as many. The time depends on the number of rows,
  not on the number of orders. The target was not changed.
- Inference is slow only when the data has a return flag, as the generated orders do.
- A proposal for a complete dataset takes 2 to 9 seconds, or 10 to 15 seconds with the model.
- The first measurement used up to 8.1 GB for Olist, because the validation copied the graph. The copy was
  removed; the results stayed the same, and all times above were measured after that.

## Explanations by the language model

Each of the four assessments (samples and full data) was explained five times.

| Result | Answers |
|---|---|
| Model text accepted in the first round | 17 of 20 |
| Refused by a check | 0 |
| Template used, because the service refused the request (rate limit) | 3 |

The model stayed very close to the facts it was given, often word for word. These runs therefore show that
correct text is accepted, but they say little about how well the checks stop a model that invents
something. That is covered by tests with prepared false sentences.

## Limits

- **Two datasets are not a statistic.** The accuracy numbers describe these files only. The reference
  mappings were not checked by a second person.
- **A language model can answer differently each time.** The matching was run once with the model.
- **The main class of a file is still chosen from the column names.** For Olist, two of four files get the
  wrong class. Their links are marked for review, but two of their other columns are not (without the model).
- **The new link rules were developed while looking at Olist**, and tested on small files of the same shape.
  A dataset of another shape may show other weaknesses.
- **Uniqueness is 100% by construction in a file of order lines.** A repeated invoice number is the normal
  form there, so a true duplicate cannot be told apart. Duplicate lines are not reported either: Online Retail
  has 5,268 lines that repeat another line completely.
- **A cancellation is reported as a wrong quantity.** Online Retail marks it with a "C" inside the invoice
  number, and a mapping can give a class only to a complete value.
- **A missing delivery date is not a violation.** 2,965 Olist orders have no date,
  and eight of them have the status "delivered".
- **NOT ASSESSABLE hides known problems.** Online Retail also breaks C5 and C6, which revenue reporting
  needs, but the missing currency decides the verdict. The problems are still in the list.
- **The full datasets need up to 7 GB of memory**, because the graph is kept in memory.

## Repeat it

Put the Olist files in `data/olist/`. Then:

```powershell
.\.venv\Scripts\python -m pip install -e ".[api,evaluation]"
.\.venv\Scripts\python scripts\download_online_retail.py
.\.venv\Scripts\python scripts\evaluate.py match
.\.venv\Scripts\python scripts\evaluate.py assess olist --orders 10000
.\.venv\Scripts\python scripts\evaluate.py assess olist
```

With `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env`, `match --llm` and `explain --llm` use the model. Only
column names and masked values are sent for the matching, and only the facts of the report for the
explanations. The results are written to `data/evaluation/`.
