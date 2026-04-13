"""Swap POL to USDC.e via Uniswap V3 on Polygon. Keeps 2 POL for gas."""
import json
import sys
import urllib.request
from eth_account import Account

# Config
RPC = "https://rpc-mainnet.matic.quiknode.pro"
WALLET_KEY = sys.argv[1] if len(sys.argv) > 1 else None
UNISWAP_V3_ROUTER = "0xE592427A0AEce92De3Edee1F18E0157C05861564"
WPOL = "0x0d500B1d8E8eF31E21C99d1Db9A6444d3ADf1270"  # WMATIC/WPOL
USDCE = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
KEEP_POL = 2  # Keep 2 POL for gas

if not WALLET_KEY:
    print("Usage: python swap_pol_to_usdce.py <private_key>")
    sys.exit(1)

account = Account.from_key(WALLET_KEY)
wallet = account.address
print(f"Wallet: {wallet}")


def rpc_call(method, params):
    payload = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
    req = urllib.request.Request(RPC, data=payload, headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read())


# Get POL balance
resp = rpc_call("eth_getBalance", [wallet, "latest"])
pol_balance = int(resp["result"], 16) / 1e18
print(f"POL balance: {pol_balance:.4f}")

swap_amount = pol_balance - KEEP_POL
if swap_amount <= 0:
    print(f"Not enough POL to swap (need > {KEEP_POL} POL)")
    sys.exit(1)

swap_wei = int(swap_amount * 1e18)
print(f"Swapping {swap_amount:.4f} POL to USDC.e (keeping {KEEP_POL} POL for gas)")

# Get nonce
resp = rpc_call("eth_getTransactionCount", [wallet, "latest"])
nonce = int(resp["result"], 16)

# Get gas price
resp = rpc_call("eth_gasPrice", [])
gas_price = int(resp["result"], 16)

# Build Uniswap V3 exactInputSingle call
# exactInputSingle((address tokenIn, address tokenOut, uint24 fee, address recipient, uint256 deadline, uint256 amountIn, uint256 amountOutMinimum, uint160 sqrtPriceLimitX96))
import time
deadline = int(time.time()) + 600  # 10 min

# Function selector for exactInputSingle
# 0x414bf389
fee = 3000  # 0.3% pool

# Encode params (tuple)
params_hex = (
    WPOL[2:].lower().zfill(64) +           # tokenIn (WPOL)
    USDCE[2:].lower().zfill(64) +           # tokenOut (USDC.e)
    hex(fee)[2:].zfill(64) +                # fee
    wallet[2:].lower().zfill(64) +           # recipient
    hex(deadline)[2:].zfill(64) +            # deadline
    hex(swap_wei)[2:].zfill(64) +            # amountIn
    "0".zfill(64) +                          # amountOutMinimum (0 = no slippage protection, risky but simple)
    "0".zfill(64)                            # sqrtPriceLimitX96 (0 = no limit)
)

calldata = "0x414bf389" + params_hex

# Build transaction
tx = {
    "to": UNISWAP_V3_ROUTER,
    "value": swap_wei,  # Send POL as value (router wraps it)
    "gas": 250000,
    "gasPrice": gas_price,
    "nonce": nonce,
    "data": bytes.fromhex(calldata[2:]),
    "chainId": 137,
}

# Sign
signed = Account.sign_transaction(tx, WALLET_KEY)
raw_tx = "0x" + signed.raw_transaction.hex()

print(f"Sending swap tx...")
resp = rpc_call("eth_sendRawTransaction", [raw_tx])

if "error" in resp:
    print(f"ERROR: {resp['error']}")
    sys.exit(1)

tx_hash = resp.get("result", "")
print(f"TX sent: {tx_hash}")
print(f"Track: https://polygonscan.com/tx/{tx_hash}")

# Wait for confirmation
print("Waiting for confirmation...")
for _ in range(60):
    time.sleep(2)
    receipt = rpc_call("eth_getTransactionReceipt", [tx_hash])
    if receipt.get("result"):
        status = receipt["result"]["status"]
        if status == "0x1":
            print("SUCCESS! POL swapped to USDC.e")
            # Check new USDC.e balance
            data = "0x70a08231" + wallet[2:].lower().zfill(64)
            resp = rpc_call("eth_call", [{"to": USDCE, "data": data}, "latest"])
            new_bal = int(resp.get("result", "0x0"), 16) / 1_000_000
            print(f"New USDC.e balance: ${new_bal:.2f}")
        else:
            print("FAILED - transaction reverted")
        break
else:
    print("Timeout waiting for confirmation")
