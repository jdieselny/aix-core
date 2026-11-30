# A:iX Core — Sovereign Edge Hardware & Cultivation Substrate

Official open-source repository for the **A:iX Core** ecosystem (`https://aix-core.com`).

- **Turnkey A:iG Appliance ($499):** Industrial autonomous cultivation controller with dual 2.5GbE, 4-channel optoisolated relays, local NVMe datalake, and 423 Photoperiod Lock Law.
- **Open DIY Bill of Materials ($297):** Full transparent BOM for self-builders.
- **A:iP Mobile Cockpit:** P2P mTLS mobile telemetry and glance controls.
- **Sister Site:** [J Diesel NY](https://jdieselny.com) for medical-grade genetics.

## Documentation

Full documentation, datasheets, UNIX man pages, and deployment guides:
👉 **[https://aix-core.com/docs](https://aix-core.com/docs)**

## License

MIT License. Copyright (c) 2026 J Diesel NY, LLC.

## agentproto — LoRa idempotent mailbox

`draft-kintzele-agentproto-lora-idempotent-mailbox-01` is the current wire revision. It defines a durable pre-execution claim and a signed `MBX-RECEIPT-v1` receipt so a lost LoRa acknowledgment does not run a handler twice. Run the harness with `python scripts/agentproto_lora_idempotent_demo.py`. Run the tests with `python -m pytest tests -q`. `IN_PROGRESS` is non-terminal.
