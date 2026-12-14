import type { CSSProperties } from "react"

const CSS = `
.aix-lora-wrap {
  max-width: 1200px;
  margin: 0 auto;
  width: 100%;
  container-type: inline-size;
  container-name: lora;
}
.aix-lora-panel {
  display: grid;
  gap: 20px;
  grid-template-columns: 1fr;
  align-items: start;
}
.aix-lora-steps {
  display: grid;
  gap: 12px;
  grid-template-columns: 1fr;
}
.aix-lora-step {
  container-type: inline-size;
  display: grid;
  gap: 8px;
  padding: 14px 16px;
  border-radius: 12px;
  background: rgba(10, 11, 15, 0.78);
  border: 1px solid rgba(52, 211, 153, 0.24);
}
.aix-lora-trace {
  margin: 0;
  padding: 14px 16px;
  border-radius: 12px;
  background: #07080C;
  border: 1px solid rgba(255, 51, 75, 0.32);
  font-family: "JetBrains Mono", "Cascadia Mono", ui-monospace, monospace;
  font-size: clamp(0.74rem, 0.68rem + 0.2vw, 0.86rem);
  line-height: 1.55;
  color: #E7ECF3;
  overflow-x: auto;
}
.aix-lora-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.aix-lora-btn-primary {
  display: inline-block;
  padding: 10px 16px;
  border-radius: 8px;
  background: #34D399;
  color: #0A0B0F;
  font-family: "JetBrains Mono", "Cascadia Mono", ui-monospace, monospace;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.05em;
  text-decoration: none;
  text-transform: uppercase;
}
.aix-lora-btn-ghost {
  display: inline-block;
  padding: 9px 14px;
  border-radius: 8px;
  border: 1px solid rgba(231, 236, 243, 0.26);
  color: #E7ECF3;
  font-family: "JetBrains Mono", "Cascadia Mono", ui-monospace, monospace;
  font-size: 12px;
  text-decoration: none;
}
.aix-lora-photo {
  width: 100%;
  height: auto;
  display: block;
  border-radius: 14px;
  border: 1px solid rgba(231, 236, 243, 0.14);
  background: #0A0B0F;
  aspect-ratio: 864 / 1080;
  object-fit: cover;
}
@container lora (min-width: 52rem) {
  .aix-lora-panel {
    grid-template-columns: minmax(0, 1.45fr) minmax(260px, 0.85fr);
    gap: 24px;
  }
  .aix-lora-steps {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
`

const card: CSSProperties = {
  background: "rgba(18, 20, 28, 0.78)",
  backdropFilter: "blur(18px)",
  border: "1px solid rgba(52, 211, 153, 0.28)",
  borderRadius: 18,
  padding: "clamp(1.1rem, 0.8rem + 1.2vw, 1.75rem)",
  color: "#E7ECF3",
  fontFamily: '"DM Sans", "Inter", "Segoe UI", sans-serif',
}

const kicker: CSSProperties = {
  margin: 0,
  color: "#34D399",
  fontFamily: '"JetBrains Mono", "Cascadia Mono", ui-monospace, monospace',
  fontSize: 12,
  letterSpacing: "0.09em",
  textTransform: "uppercase",
}

const stepNum: CSSProperties = {
  margin: 0,
  color: "#FF334B",
  fontFamily: '"JetBrains Mono", "Cascadia Mono", ui-monospace, monospace',
  fontSize: 11,
  letterSpacing: "0.08em",
  textTransform: "uppercase",
}

const stepHeading: CSSProperties = {
  margin: 0,
  fontSize: 15,
  color: "#FFFFFF",
}

const stepCopy: CSSProperties = {
  margin: 0,
  fontSize: 13.5,
  lineHeight: 1.5,
  color: "#B9C2D3",
}

const pillRow: CSSProperties = {
  display: "flex",
  flexWrap: "wrap",
  gap: 8,
}

const pill: CSSProperties = {
  fontFamily: '"JetBrains Mono", "Cascadia Mono", ui-monospace, monospace',
  fontSize: 11,
  padding: "4px 9px",
  borderRadius: 999,
  background: "rgba(52, 211, 153, 0.12)",
  border: "1px solid rgba(52, 211, 153, 0.35)",
  color: "#34D399",
}

const IETF_DATATRACKER_URL =
  "https://datatracker.ietf.org/doc/draft-kintzele-agentproto-lora-idempotent-mailbox/01/"
const IETF_HTML_URL =
  "https://datatracker.ietf.org/doc/html/draft-kintzele-agentproto-lora-idempotent-mailbox-01"
const GITHUB_URL = "https://github.com/jdieselny/aix-core"

export function LoraGardenShowcase() {
  const photoMarkup =
    '<img class="aix-lora-photo" src="/hardware/lora_garden_radio_915mhz.webp" alt="915 MHz Meshtastic LoRa handheld displaying !garden telemetry receipt beside A:iG edge controller" width="864" height="1080" loading="lazy" decoding="async" sizes="(min-width: 960px) 360px, 100vw" />'

  return (
    <section
      id="lora-garden"
      data-showcase="lora-garden"
      aria-labelledby="lora-garden-heading"
      className="aix-lora-wrap"
    >
      <style>{CSS}</style>
      <article className="aix-glass" style={card}>
        <div className="aix-lora-panel">
          <div style={{ display: "grid", gap: 16 }}>
            <header style={{ display: "grid", gap: 8 }}>
              <p style={kicker}>[ LIVE OFF-GRID RF COMMAND PLANE · IETF INTERNET-DRAFT ]</p>
              <h2 id="lora-garden-heading" className="aix-display" style={{ margin: 0 }}>
                Text <code>!garden</code> Over 915 MHz Meshtastic LoRa. Zero Internet. Zero Double-Fires.
              </h2>
              <p style={{ margin: 0, color: "#C6CFDF", lineHeight: 1.55, maxWidth: "66ch" }}>
                Before the sci-fi robotics and projection HUDs below, here is the real wire running every day:
                a $35 handheld 915 MHz Meshtastic radio sends a private Curve25519 DM directly to your local{" "}
                <strong>A:iG</strong> gateway. No cloud, no DNS, no subscription—and crash-safe idempotent receipts
                that never double-water a room when a radio packet drops mid-air.
              </p>
              <div style={pillRow}>
                <span style={pill}>906.875 MHz LongFast</span>
                <span style={pill}>&lt;= 189 B Signed MB1 Receipt</span>
                <span style={pill}>12.75 ms Local Turnaround</span>
                <span style={pill}>RFC 8785 JCS + Ed25519</span>
                <span style={pill}>IETF -01 Live (2026-12-13)</span>
              </div>
            </header>

            <div className="aix-lora-steps">
              <article className="aix-lora-step" data-lora-step="1">
                <p style={stepNum}>01 · Pocket Radio DM</p>
                <h3 style={stepHeading}>Send <code>!garden</code> via Meshtastic</h3>
                <p style={stepCopy}>
                  Send an encrypted Curve25519 Direct Message from an enrolled handheld radio. Public Channel-0
                  broadcasts fail closed as <code>BROADCAST_IGNORED</code>.
                </p>
              </article>

              <article className="aix-lora-step" data-lora-step="2">
                <p style={stepNum}>02 · Sovereign A:iG Gateway</p>
                <h3 style={stepHeading}>Claim Durably Before Acting</h3>
                <p style={stepCopy}>
                  The edge gateway verifies the Ed25519 signature over canonical JSON and publishes an atomic{" "}
                  <code>IN_FLIGHT</code> claim (<code>link(2)</code> + <code>fsync</code>) before touching a
                  relay or reading sensors.
                </p>
              </article>

              <article className="aix-lora-step" data-lora-step="3">
                <p style={stepNum}>03 · Signed MB1 Receipt</p>
                <h3 style={stepHeading}>Safe Retries Under 200 Bytes</h3>
                <p style={stepCopy}>
                  Returns a 173-byte signed <code>MB1</code> receipt with one of 7 deterministic statuses (plus
                  125-byte <code>MR1</code> key revocation). If your return packet collides on air, retrying returns
                  the cached receipt—never a duplicate actuation.
                </p>
              </article>
            </div>

            <pre className="aix-lora-trace" aria-label="Live 915 MHz LoRa !garden exchange">
              <code>
                {"TX (Handheld -> Gateway A, 906.875 MHz PKC DM):  > !garden\n"}
                {"RX (12.75 ms, 189B InterMeshFrame / 173B MB1):   Garden: Room Alpha 68F VPD 1.05 | Fan 01=ON Pump 001=09:00,17:00\n"}
                {"STATUS: ACCEPTED_EXECUTED_ONCE (code=1) | retry_safe=false | Ed25519: VERIFIED"}
              </code>
            </pre>

            <footer className="aix-lora-actions">
              <a
                className="aix-lora-btn-primary"
                href={IETF_DATATRACKER_URL}
                target="_blank"
                rel="noopener noreferrer"
              >
                Read IETF Draft (-01)
              </a>
              <a
                className="aix-lora-btn-ghost"
                href={IETF_HTML_URL}
                target="_blank"
                rel="noopener noreferrer"
              >
                HTMLized Spec
              </a>
              <a
                className="aix-lora-btn-ghost"
                href={GITHUB_URL}
                target="_blank"
                rel="noopener noreferrer"
              >
                Open Reference Harness
              </a>
              <a className="aix-lora-btn-ghost" href="#storefront">
                See A:iG Hardware &darr;
              </a>
            </footer>
          </div>

          <div
            style={{ display: "grid", gap: 8 }}
            dangerouslySetInnerHTML={{ __html: photoMarkup }}
          />
        </div>
      </article>
    </section>
  )
}
