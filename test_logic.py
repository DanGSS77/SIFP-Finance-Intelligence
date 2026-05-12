import re

months_map = {
    "JAN": "01", "FEV": "02", "MAR": "03", "ABR": "04",
    "MAI": "05", "JUN": "06", "JUL": "07", "AGO": "08",
    "SET": "09", "OUT": "10", "NOV": "11", "DEZ": "12"
}
months_int = {k: int(v) for k, v in months_map.items()}
fatura_re = re.compile(r"FATURA .* (" + "|".join(months_map.keys()) + r") (\d{4})")

line = "FATURA 12 FEV 2026 EMISSÃO E ENVIO 05 FEV 2026"
m = fatura_re.search(line)
if m:
    print(f"Match: {m.groups()}")
else:
    print("No match")

line2 = "05 JAN •••• 9151 Mercadolivre*Mercadol - Parcela 2/5 R$ 35,80"
parts = line2.split()
print(f"Parts: {parts}")
if len(parts) >= 4 and parts[0].isdigit() and parts[1].upper() in months_map:
    print("Pattern matched")
    amt_idx = -1
    for i in range(len(parts)-1, 1, -1):
        if "," in parts[i] and any(c.isdigit() for c in parts[i]):
            amt_idx = i
            break
    print(f"amt_idx: {amt_idx}")
