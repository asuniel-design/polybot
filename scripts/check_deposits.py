"""Check all USDC.e transfers to/from bot wallet on Polygon."""
import json
import urllib.request

wallet = "0x12B669dE302B29833EdE24C5a5C607Fa4c27f96c"
usdc_e = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
transfer_topic = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
wallet_padded = "0x" + wallet.lower().replace("0x", "").zfill(64)

def query_logs(from_topic, to_topic):
    payload = {
        "jsonrpc": "2.0",
        "method": "eth_getLogs",
        "params": [{"fromBlock": "0x0", "toBlock": "latest", "address": usdc_e, "topics": [transfer_topic, from_topic, to_topic]}],
        "id": 1,
    }
    req = urllib.request.Request("https://polygon-rpc.com", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    resp = json.loads(urllib.request.urlopen(req, timeout=30).read())
    return resp.get("result", [])

# Transfers IN
logs_in = query_logs(None, wallet_padded)
total_in = 0
for log in logs_in:
    amount = int(log["data"], 16) / 1_000_000
    sender = "0x" + log["topics"][1][-40:]
    print("IN:  ${:.6f} from {}".format(amount, sender))
    total_in += amount

# Transfers OUT
logs_out = query_logs(wallet_padded, None)
total_out = 0
for log in logs_out:
    amount = int(log["data"], 16) / 1_000_000
    to = "0x" + log["topics"][2][-40:]
    print("OUT: ${:.6f} to {}".format(amount, to))
    total_out += amount

print("---")
print("Total in:  ${:.2f}".format(total_in))
print("Total out: ${:.2f}".format(total_out))
print("Net:       ${:.2f}".format(total_in - total_out))

# Also check POL balance
pol_payload = {
    "jsonrpc": "2.0",
    "method": "eth_getBalance",
    "params": [wallet, "latest"],
    "id": 3,
}
req = urllib.request.Request("https://polygon-rpc.com", data=json.dumps(pol_payload).encode(), headers={"Content-Type": "application/json"})
resp = json.loads(urllib.request.urlopen(req, timeout=15).read())
pol_balance = int(resp.get("result", "0x0"), 16) / 1e18
print("\nPOL balance: {:.4f} POL".format(pol_balance))
