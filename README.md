# pyopengate

Async Python client library for the [OpenGate](https://opengate.io) cellular and parking gate opening API (`https://api.opengate.io`).

Built with `aiohttp` and typed dataclasses, designed for standalone automation scripts and the [ha-opengate](https://github.com/bentekkie/ha-opengate) Home Assistant Marketplace integration.

## Installation

```bash
pip install pyopengate
```

## Quick Start

### Authenticate with SMS OTP

```python
import asyncio
from pyopengate import OpenGateClient

async def main() -> None:
    async with OpenGateClient() as client:
        await client.async_generate_sms_code(ext="972", phone="0501234567")
        code = input("Enter SMS OTP code: ")
        profile = await client.async_verify_sms_code(
            ext="972",
            phone="0501234567",
            sms_code=code,
        )
        print("Authenticated uqid:", profile["uqid"])

asyncio.run(main())
```

### List Gates & Trigger Opening

```python
import asyncio
from pyopengate import OpenGateClient

async def main() -> None:
    async with OpenGateClient(uqid="YOUR_UQID") as client:
        snapshot = await client.async_fetch_snapshot()
        for gate in snapshot.gates.values():
            print(gate.gate_id, gate.name, gate.address_name)

        first_gate = next(iter(snapshot.gates.values()))
        await client.async_call_gate(first_gate.gate_id)

asyncio.run(main())
```

## Supported Features

- SMS OTP login (`/sms/generateSmsCode`, `/sms/verifySmsCode`) and session validation (`/customers/isLogged`)
- Typed account snapshot parsing (`/addresses`, `/gates`, `/gates/callHistory/<gatePhone>`)
- Remote gate triggering (`/gates/callNow`) with typed rejection errors (`trialEnd`, `blocked`, `gateNotClooseToAddress`, `clocksModeIsActive_protectGate`, `limitedCallDistance`)
- Parking lot gate triggering (`/parkinglots/opengate`)
- Manager actions: authorized customers and parking managers management
- Client-side 1 req/sec `POST` throttling matching the OpenGate mobile client

## License

MIT
