"""Seeded generator for the SYNTHETIC LoanQuery NBFC dataset (12 tables).

NOT Mahindra Finance data. NOT real people. Names, PANs, phones and registration numbers are random.
Run: python data/generate.py   -> data/out/*.csv and data/out/loanquery.duckdb
Column order comes from dictionary/data_dictionary.yaml (tests check they match).
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "out"
DICT = ROOT / "dictionary" / "data_dictionary.yaml"
SEED = 42
AS_OF = date(2026, 12, 1)
N_CUSTOMERS = 5000
N_APPLICATIONS = 7500

STATES = {
    "Maharashtra": ["Mumbai", "Pune", "Nashik", "Nagpur"],
    "Gujarat": ["Ahmedabad", "Surat", "Rajkot"],
    "Rajasthan": ["Jaipur", "Jodhpur", "Kota"],
    "Uttar Pradesh": ["Lucknow", "Kanpur", "Agra", "Varanasi"],
    "Madhya Pradesh": ["Indore", "Bhopal", "Jabalpur"],
    "Tamil Nadu": ["Chennai", "Coimbatore", "Madurai"],
    "Karnataka": ["Bengaluru", "Mysuru", "Hubballi"],
    "Punjab": ["Ludhiana", "Amritsar", "Patiala"],
    "West Bengal": ["Kolkata", "Siliguri", "Durgapur"],
    "Telangana": ["Hyderabad", "Warangal"],
}
REGION = {"Maharashtra": "West", "Gujarat": "West", "Rajasthan": "North", "Uttar Pradesh": "North",
          "Punjab": "North", "Madhya Pradesh": "Central", "Tamil Nadu": "South", "Karnataka": "South",
          "Telangana": "South", "West Bengal": "East"}
FIRST = ["Aarav", "Vivaan", "Aditya", "Rohan", "Arjun", "Sai", "Ishaan", "Kabir", "Ravi", "Suresh", "Ramesh",
         "Priya", "Ananya", "Diya", "Kavya", "Sneha", "Pooja", "Lakshmi", "Meera", "Sunita", "Harpreet", "Gurpreet",
         "Imran", "Ayesha", "Joseph", "Mary", "Venkat", "Lalit", "Mohan", "Geeta"]
LAST = ["Sharma", "Patel", "Singh", "Kumar", "Reddy", "Iyer", "Nair", "Deshmukh", "Patil", "Yadav", "Gupta",
        "Chauhan", "Joshi", "Das", "Banerjee", "Khan", "Gill", "Rao", "Pillai", "Jadhav"]
VTYPES = ["tractor", "suv", "two_wheeler", "commercial"]
VT_WEIGHTS = [0.35, 0.25, 0.25, 0.15]
PRICE = {"tractor": (550_000, 1_200_000), "suv": (900_000, 2_200_000), "two_wheeler": (70_000, 180_000),
         "commercial": (800_000, 3_500_000)}
MAKES = {"tractor": ["Agrimax", "FieldPro", "Kisan Motors"], "suv": ["Roadstar", "Terrain Auto", "Urbanex"],
         "two_wheeler": ["Zipline", "Swift Moto", "Ridex"], "commercial": ["Haulmark", "CargoLine", "Transit Works"]}


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, 28))


def rand_date(rng: random.Random, start: date, end: date) -> date:
    return start + timedelta(days=rng.randint(0, (end - start).days))


def dpd_bucket(dpd: int) -> str:
    if dpd <= 0:
        return "0"
    if dpd <= 30:
        return "1-30"
    if dpd <= 60:
        return "31-60"
    if dpd <= 90:
        return "61-90"
    return "90+"


def name(rng):
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def generate() -> dict[str, pd.DataFrame]:
    rng = random.Random(SEED)
    T: dict[str, list[dict]] = {k: [] for k in ["branches", "employees", "dealers", "products", "customers",
                                                 "kyc_records", "vehicles", "applications", "loans",
                                                 "emi_schedule", "payments", "collection_contacts"]}
    # branches: 2 per city
    bid = 0
    for st, cities in STATES.items():
        for c in cities:
            for suffix in ["Main", "Rural"]:
                bid += 1
                T["branches"].append(dict(branch_id=bid, branch_name=f"{c} {suffix}", city=c, state=st,
                                          region=REGION[st], opened_date=rand_date(rng, date(2005, 1, 1), date(2020, 12, 31))))
    branches = T["branches"]
    # employees: per branch 1 manager, 2 sales, 1 credit, 2 collection
    eid = 0
    emp_by_role: dict[tuple[int, str], list[int]] = {}
    for b in branches:
        for role, n in [("branch_manager", 1), ("sales_officer", 2), ("credit_officer", 1), ("collection_agent", 2)]:
            for _ in range(n):
                eid += 1
                T["employees"].append(dict(employee_id=eid, branch_id=b["branch_id"], full_name=name(rng), role=role,
                                           join_date=rand_date(rng, date(2012, 1, 1), date(2024, 6, 30))))
                emp_by_role.setdefault((b["branch_id"], role), []).append(eid)
    # dealers: 2 per branch
    did = 0
    dealers_by_branch: dict[int, list[dict]] = {}
    for b in branches:
        for _ in range(2):
            did += 1
            vt = rng.choices(VTYPES, VT_WEIGHTS)[0]
            d = dict(dealer_id=did, dealer_name=f"{rng.choice(LAST)} {rng.choice(['Motors', 'Auto', 'Tractors', 'Wheels', 'Automobiles'])}",
                     branch_id=b["branch_id"], city=b["city"], state=b["state"], vehicle_category=vt)
            T["dealers"].append(d)
            dealers_by_branch.setdefault(b["branch_id"], []).append(d)
    # products
    pid = 0
    prod_by_vt: dict[str, list[dict]] = {}
    for vt, base, ten in [("tractor", 13.5, 60), ("suv", 9.5, 84), ("two_wheeler", 15.0, 36), ("commercial", 12.0, 60)]:
        for scheme, adj in [("Standard", 0.0), ("Saral", 1.5)]:
            pid += 1
            p = dict(product_id=pid, product_name=f"{vt.replace('_', ' ').title()} Loan {scheme}", vehicle_type=vt,
                     interest_rate_pct=base + adj, max_tenure_months=ten)
            T["products"].append(p)
            prod_by_vt.setdefault(vt, []).append(p)
    # customers + kyc
    kid = 0
    for cid in range(1, N_CUSTOMERS + 1):
        st = rng.choice(list(STATES))
        occ = rng.choices(["farmer", "salaried", "self_employed", "transporter", "business_owner"], [0.35, 0.25, 0.2, 0.1, 0.1])[0]
        created = rand_date(rng, date(2019, 1, 1), date(2026, 6, 30))
        T["customers"].append(dict(
            customer_id=cid, full_name=name(rng), phone=f"9{rng.randint(100000000, 999999999)}",
            pan_number="".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(5)) + f"{rng.randint(1000, 9999)}" + rng.choice("ABCDEFGHJK"),
            date_of_birth=rand_date(rng, date(1960, 1, 1), date(2003, 12, 31)), gender=rng.choice("MF"),
            city=rng.choice(STATES[st]), state=st, occupation=occ,
            annual_income_inr=float(round(rng.uniform(180_000, 2_400_000), -3)), created_date=created))
        for doc in rng.sample(["aadhaar", "pan", "voter_id", "driving_licence", "passport"], rng.choice([1, 2, 2, 3])):
            kid += 1
            r = rng.random()
            if r < 0.05:
                status, ver, exp = "pending", None, None
            else:
                ver = rand_date(rng, created - timedelta(days=30), min(created + timedelta(days=60), AS_OF))
                exp = add_months(ver, rng.choice([36, 60, 96, 120]))
                status = "expired" if exp < AS_OF else "verified"
            T["kyc_records"].append(dict(kyc_id=kid, customer_id=cid, document_type=doc, verified_date=ver,
                                         expiry_date=exp, kyc_status=status))
    customers = T["customers"]
    # applications, vehicles, loans, emi, payments, collections
    loan_id = emi_id = pay_id = contact_id = 0
    for app_id in range(1, N_APPLICATIONS + 1):
        cust = rng.choice(customers)
        b = rng.choice(branches)
        dealer = rng.choice(dealers_by_branch[b["branch_id"]])
        vt = dealer["vehicle_category"] if rng.random() < 0.8 else rng.choices(VTYPES, VT_WEIGHTS)[0]
        prod = rng.choice(prod_by_vt[vt])
        price = float(round(rng.uniform(*PRICE[vt]), -3))
        T["vehicles"].append(dict(vehicle_id=app_id, vehicle_type=vt, make=rng.choice(MAKES[vt]),
                                  model=f"{rng.choice(['X', 'Pro', 'Max', 'Neo', 'Prime'])}-{rng.randint(10, 99)}",
                                  registration_number=f"{rng.choice(['MH', 'GJ', 'RJ', 'UP', 'MP', 'TN', 'KA', 'PB', 'WB', 'TS'])}{rng.randint(1, 50):02d}{rng.choice('ABCDEFGHJK')}{rng.choice('ABCDEFGHJK')}{rng.randint(1000, 9999)}",
                                  manufacture_year=rng.randint(2022, 2026), ex_showroom_price_inr=price))
        app_date = rand_date(rng, max(cust["created_date"], date(2022, 1, 1)), date(2026, 11, 15))
        requested = float(round(price * rng.uniform(0.6, 0.9), -3))
        r = rng.random()
        status = "approved" if r < 0.8 else ("rejected" if r < 0.95 else "pending")
        if app_date > date(2026, 10, 25) and status == "approved":
            status = "pending"
        reason = rng.choice(["low_cibil", "income_insufficient", "kyc_incomplete", "policy_negative_area"]) if status == "rejected" else None
        T["applications"].append(dict(application_id=app_id, customer_id=cust["customer_id"], product_id=prod["product_id"],
                                      dealer_id=dealer["dealer_id"], branch_id=b["branch_id"],
                                      employee_id=rng.choice(emp_by_role[(b["branch_id"], "sales_officer")]),
                                      vehicle_id=app_id, application_date=app_date, requested_amount_inr=requested,
                                      status=status, rejection_reason=reason))
        if status != "approved":
            continue
        loan_id += 1
        disb = app_date + timedelta(days=rng.randint(2, 20))
        tenure = rng.choice([t for t in [12, 24, 36, 48, 60, 84] if t <= prod["max_tenure_months"]])
        rate = prod["interest_rate_pct"] + rng.choice([-0.5, 0.0, 0.5, 1.0])
        i = rate / 1200
        emi = round(requested * i * (1 + i) ** tenure / ((1 + i) ** tenure - 1), 2)
        due_dates = [add_months(disb, k) for k in range(1, tenure + 1)]
        due_dates = [d for d in due_dates if d <= AS_OF]
        n_due = len(due_dates)
        profile = rng.choices(["good", "late", "delinquent", "npa"], [0.72, 0.15, 0.09, 0.04])[0]
        n_overdue = 0
        if n_due >= 1 and profile == "delinquent":
            n_overdue = min(n_due, rng.choice([1, 1, 2, 2, 3]))
        elif n_due >= 4 and profile == "npa":
            n_overdue = min(n_due, rng.randint(4, 8))
        agents = emp_by_role[(b["branch_id"], "collection_agent")]
        for k, due in enumerate(due_dates, start=1):
            emi_id += 1
            overdue = k > n_due - n_overdue
            late = (not overdue) and (profile in ("late", "delinquent", "npa") and rng.random() < 0.35 or rng.random() < 0.04)
            if overdue:
                st_, paid = "overdue", None
            elif late:
                st_, paid = "paid_late", min(due + timedelta(days=rng.randint(3, 25)), AS_OF)
            else:
                st_, paid = "paid", due
            T["emi_schedule"].append(dict(emi_id=emi_id, loan_id=loan_id, installment_no=k, due_date=due,
                                          emi_amount_inr=emi, status=st_, paid_date=paid))
            mode = rng.choices(["nach", "upi", "cash", "cheque"], [0.7, 0.15, 0.1, 0.05])[0]
            if overdue or late:
                if rng.random() < 0.8:  # NACH bounce on due date
                    pay_id += 1
                    T["payments"].append(dict(payment_id=pay_id, loan_id=loan_id, emi_id=emi_id, payment_date=due, amount_inr=emi,
                                              payment_mode="nach", payment_status="bounced",
                                              bounce_reason=rng.choices(["insufficient_funds", "account_closed", "signature_mismatch", "mandate_cancelled"], [0.7, 0.1, 0.1, 0.1])[0]))
                if late:
                    pay_id += 1
                    T["payments"].append(dict(payment_id=pay_id, loan_id=loan_id, emi_id=emi_id, payment_date=paid, amount_inr=emi,
                                              payment_mode=rng.choice(["upi", "cash", "nach"]), payment_status="success", bounce_reason=None))
            else:
                pay_id += 1
                T["payments"].append(dict(payment_id=pay_id, loan_id=loan_id, emi_id=emi_id, payment_date=due, amount_inr=emi,
                                          payment_mode=mode, payment_status="success", bounce_reason=None))
        dpd = (AS_OF - due_dates[n_due - n_overdue]).days if n_overdue else 0
        paid_count = n_due - n_overdue
        outstanding = requested * ((1 + i) ** tenure - (1 + i) ** paid_count) / ((1 + i) ** tenure - 1)
        closed = n_due == tenure and n_overdue == 0
        loan_status = "closed" if closed else ("npa" if dpd > 90 else "active")
        T["loans"].append(dict(loan_id=loan_id, application_id=app_id, customer_id=cust["customer_id"], product_id=prod["product_id"],
                               branch_id=b["branch_id"], vehicle_id=app_id, disbursement_date=disb, principal_inr=requested,
                               interest_rate_pct=rate, tenure_months=tenure, emi_amount_inr=emi,
                               outstanding_principal_inr=0.0 if closed else round(outstanding, 2), dpd=dpd,
                               dpd_bucket=dpd_bucket(dpd), loan_status=loan_status))
        if dpd > 0:
            for _ in range(rng.randint(1, 4)):
                contact_id += 1
                outcome = rng.choices(["promise_to_pay", "paid", "no_response", "refused", "wrong_number"], [0.35, 0.1, 0.35, 0.12, 0.08])[0]
                T["collection_contacts"].append(dict(
                    contact_id=contact_id, loan_id=loan_id, employee_id=rng.choice(agents),
                    contact_date=rand_date(rng, AS_OF - timedelta(days=min(dpd, 120)), AS_OF),
                    contact_type=rng.choices(["call", "field_visit", "sms"], [0.6, 0.25, 0.15])[0], outcome=outcome,
                    promised_amount_inr=emi if outcome == "promise_to_pay" else None))
    spec = yaml.safe_load(DICT.read_text(encoding="utf-8"))["tables"]
    dfs = {}
    for t, rows in T.items():
        cols = [c["name"] for c in spec[t]["columns"]]
        df = pd.DataFrame(rows, columns=cols)
        for c in spec[t]["columns"]:
            if c["type"] == "DATE":
                df[c["name"]] = pd.to_datetime(df[c["name"]])
        dfs[t] = df
    return dfs


def write(dfs: dict[str, pd.DataFrame]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    db_path = OUT / "loanquery.duckdb"
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    spec = yaml.safe_load(DICT.read_text(encoding="utf-8"))["tables"]
    for t, df in dfs.items():
        df.to_csv(OUT / f"{t}.csv", index=False, date_format="%Y-%m-%d")
        con.register("tmp_df", df)
        sel = ", ".join(f'CAST("{c["name"]}" AS {c["type"]}) AS {c["name"]}' for c in spec[t]["columns"])
        con.execute(f"CREATE TABLE {t} AS SELECT {sel} FROM tmp_df")
        con.unregister("tmp_df")
    con.close()
    return db_path


if __name__ == "__main__":
    dfs = generate()
    path = write(dfs)
    print("SYNTHETIC data (not Mahindra Finance data) written to", path)
    for t, df in dfs.items():
        print(f"  {t:20s} {len(df):>7d} rows")
