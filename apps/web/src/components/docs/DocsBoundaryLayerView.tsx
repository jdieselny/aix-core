import React from "react"

const H2: React.CSSProperties = {
  fontSize: "1.6rem",
  fontWeight: 800,
  color: "#FFFFFF",
  marginTop: "2.5rem",
  marginBottom: "0.85rem",
}

const H3: React.CSSProperties = {
  fontSize: "1.15rem",
  fontWeight: 700,
  color: "#34D399",
  marginTop: "1.75rem",
  marginBottom: "0.6rem",
}

const P: React.CSSProperties = {
  color: "#CBD5E1",
  fontSize: "1rem",
  lineHeight: 1.8,
  marginBottom: "1rem",
}

const UL: React.CSSProperties = {
  color: "#CBD5E1",
  fontSize: "1rem",
  lineHeight: 1.8,
  marginBottom: "1rem",
  paddingLeft: "1.35rem",
}

const tableStyle: React.CSSProperties = {
  width: "100%",
  borderCollapse: "collapse",
  marginBottom: "1.5rem",
  fontSize: "0.92rem",
}

const thStyle: React.CSSProperties = {
  textAlign: "left",
  padding: "0.55rem 0.7rem",
  borderBottom: "1px solid rgba(52, 211, 153, 0.4)",
  color: "#34D399",
  fontWeight: 700,
  fontSize: "0.8rem",
  letterSpacing: "0.04em",
  textTransform: "uppercase",
}

const tdStyle: React.CSSProperties = {
  padding: "0.5rem 0.7rem",
  borderBottom: "1px solid rgba(148, 163, 184, 0.15)",
  color: "#CBD5E1",
}

function Callout({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div
      style={{
        background: "linear-gradient(135deg, rgba(52, 211, 153, 0.08), rgba(255, 51, 75, 0.05))",
        border: "1px solid rgba(52, 211, 153, 0.3)",
        borderRadius: "12px",
        padding: "1.4rem 1.6rem",
        margin: "1.75rem 0",
      }}
    >
      <p style={{ color: "#34D399", fontWeight: 700, margin: "0 0 0.4rem", fontSize: "0.95rem" }}>
        {title}
      </p>
      <div style={{ color: "#CBD5E1", fontSize: "0.95rem", lineHeight: 1.7, margin: 0 }}>{children}</div>
    </div>
  )
}

function Table({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <table style={tableStyle}>
      <thead>
        <tr>
          {head.map((h) => (
            <th key={h} style={thStyle}>
              {h}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            {r.map((c, j) => (
              <td key={j} style={tdStyle}>
                {c}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function DocsBoundaryLayerView() {
  return (
    <article style={{ lineHeight: 1.75 }}>
      <div
        style={{
          display: "inline-block",
          padding: "0.25rem 0.75rem",
          background: "rgba(52, 211, 153, 0.1)",
          border: "1px solid rgba(52, 211, 153, 0.3)",
          borderRadius: "4px",
          color: "#34D399",
          fontSize: "0.75rem",
          fontWeight: 700,
          letterSpacing: "0.1em",
          textTransform: "uppercase",
          marginBottom: "1rem",
          fontFamily: 'ui-monospace, "JetBrains Mono", monospace',
        }}
      >
        APPLIED NOTE // AN-002
      </div>

      <h1 style={{ fontSize: "2.5rem", fontWeight: 800, color: "#FFFFFF", marginBottom: "0.75rem" }}>
        The Boundary Layer Problem
      </h1>

      <p style={{ color: "#94A3B8", fontSize: "1.15rem", marginBottom: "2.5rem" }}>
        Why the day-to-night transition — and not average VPD — decides powdery mildew outcomes in
        sealed, filtered grow spaces.
      </p>

      <Callout title="Abstract">
        Powdery mildew colonises the leaf surface, and the leaf surface maintains a microclimate that
        bulk sensors do not sample and cannot infer: a boundary layer of still air, humidified by
        transpiration and cooled by radiation to nearby cold surfaces, routinely at or near saturation
        while the room probe reads a comfortable 65%. Bulk VPD is a proxy for what the pathogen
        experiences, and a weak one. The dangerous exposure is a transition, not an average — and the
        control that matters is scheduled air exchange with filtration and positive pressure held
        together as one system.
      </Callout>

      <h2 style={H2}>1. What the standard measurements tell you</h2>
      <Table
        head={["Measurement", "What it is", "What it is not"]}
        rows={[
          ["Air temperature", "Bulk air, one point, mid-canopy or wall-mounted", "Leaf temperature"],
          ["Relative humidity", "Vapour as a fraction of saturation at that air temperature", "Humidity in the still air against the leaf"],
          ["VPD", "Saturation deficit of the bulk air", "The gradient the leaf actually experiences"],
          ["DLI", "Integrated photons per day", "Anything about the boundary layer"],
        ]}
      />
      <p style={P}>
        Every one of these is a <strong>room-scale</strong> quantity. The pathogen operates at{" "}
        <strong>millimetre scale</strong>. Between the two sits a layer of unstirred air whose
        resistance to vapour transport is comparable to the stomata&rsquo;s own.
      </p>

      <h2 style={H2}>2. Three reasons a leaf is wetter than your sensor says</h2>

      <h3 style={H3}>2.1 Condensation depends on dew point</h3>
      <p style={P}>
        Water condenses when a surface falls below the <em>dew point</em> of the air touching it. It
        does not require room humidity near 100%.
      </p>
      <Table
        head={["Air temp", "RH", "Dew point", "Margin"]}
        rows={[
          ["78.7 °F", "48%", "57.1 °F", "21.6 °F"],
          ["72.0 °F", "55%", "55.0 °F", "17.0 °F"],
          ["68.0 °F", "68%", "57.1 °F", "10.9 °F"],
          ["66.0 °F", "73%", "57.1 °F", "8.9 °F"],
        ]}
      />
      <p style={P}>
        At 68 °F and 68% RH — a reading most cultivators would call dry — the air is only 11 °F above
        its dew point. A leaf with a clear radiative view of a cold wall can lose 11 °F.
      </p>

      <h3 style={H3}>2.2 Radiative cooling runs the leaf below air temperature</h3>
      <p style={P}>
        When the lamp goes out, radiant load disappears but the leaf still radiates to its
        surroundings. If those surfaces are colder than the leaf, the leaf settles below air
        temperature.
      </p>
      <Table
        head={["Leaf temp", "RH at leaf", "VPD at leaf", "Condensing?"]}
        rows={[
          ["68.0 °F", "68%", "0.75 kPa", "no"],
          ["64.0 °F", "78%", "0.45 kPa", "no"],
          ["60.0 °F", "90%", "0.18 kPa", "no"],
          ["58.0 °F", "97%", "0.06 kPa", "no"],
          ["56.0 °F", "100%", "0.00 kPa", "YES"],
        ]}
      />
      <p style={P}>
        A 10 °F radiative depression is not exotic in a sealed tent against an exterior wall. An
        infrared leaf thermometer is worth more here than a second air probe.
      </p>

      <h3 style={H3}>2.3 The boundary layer is its own climate</h3>
      <p style={P}>
        Even with zero temperature difference, vapour leaving the stomata accumulates in the still
        millimetre of air against the leaf. In moving air that layer is thin and continuously
        replaced; in still air it thickens until local humidity climbs toward saturation. This is
        ordinary boundary-layer mass transfer, and it is the mechanism behind the oldest piece of
        extension advice in the book: keep the canopy moving.
      </p>
      <Callout title="The counter-intuitive part">
        A fan may barely move the number on your RH sensor and still be doing the most valuable thing
        in the room — replacing the air against the leaf before it saturates.
      </Callout>

      <h2 style={H2}>3. The transition is the exposure</h2>

      <h3 style={H3}>3.1 Most of the RH spike is arithmetic</h3>
      <p style={P}>
        Our Night Tent at lights-on steady state: <strong>78.7 °F / 47.5%</strong>, absolute moisture{" "}
        <strong>1.591 kPa</strong>. Cool that same air to 68 °F with no water added at all:
      </p>
      <Table
        head={["Target temp", "RH if nothing is added", "VPD"]}
        rows={[
          ["76 °F", "51.9%", "1.47"],
          ["72 °F", "59.4%", "1.09"],
          ["70 °F", "63.6%", "0.91"],
          ["68 °F", "68.1%", "0.75"],
          ["66 °F", "72.9%", "0.59"],
        ]}
      />
      <p style={P}>
        That is a <strong>+20.6 point swing from temperature change alone.</strong> In our measured
        data the absolute moisture actually fell slightly across the transition. The spike is the air
        losing capacity, not the plants releasing water — so you cannot fix a capacity problem by
        removing water alone.
      </p>

      <h3 style={H3}>3.2 Powdery mildew responds in a hump, not a ramp</h3>
      <p style={P}>
        Carroll &amp; Wilcox (2003) studied grapevine powdery mildew at 25 ± 2 °C across 39–98% RH.
        Germination frequency rose <strong>linearly</strong> with humidity to about 84% RH, then{" "}
        <strong>fell sharply</strong> above a mean of roughly 87%. Disease peaked near 85% RH. VPD was
        a slightly better predictor than RH.
      </p>
      <p style={P}>
        Two consequences cut against common practice. First, &ldquo;higher RH is worse&rdquo; is false
        at the top end — supersaturated air is past the optimum, not at it. Second, the exposure
        variable is <strong>time-in-band</strong>, not peak value. A tent climbing from 55% to 95%
        spends a finite number of minutes between 70% and 87%. That transit is the window.
      </p>
      <Callout title="Reframed control objective">
        Do not ask &ldquo;how high did RH get?&rdquo; Ask &ldquo;how long did the leaf spend in the
        favourable band, and how still was the air while it did?&rdquo;
      </Callout>

      <h3 style={H3}>3.3 Our measured transition</h3>
      <pre
        style={{
          background: "#12131b",
          border: "1px solid #1e2030",
          borderRadius: "8px",
          padding: "1rem 1.2rem",
          color: "#94A3B8",
          fontSize: "0.85rem",
          overflowX: "auto",
          lineHeight: 1.6,
        }}
      >{`17:55   67.0 F  56.5%   VPD 0.98    dark
18:08   69.2 F  56.6%   VPD 1.06    lamps on
18:48   77.4 F  48.2%   VPD 1.67
19:13   78.2 F  47.3%   VPD 1.74    steady`}</pre>
      <p style={P}>
        The morning event is this curve run backwards, compressed into about an hour — a VPD round trip
        of 0.96 → 1.74 → 0.96 kPa every day of flower. Note which direction is dangerous. Warming
        drives VPD <em>up</em>, away from condensation risk. Cooling drives it <em>down</em> through
        the favourable band toward the dew point. Only one of the two daily transitions needs
        managing.
      </p>

      <h2 style={H2}>4. Air exchange, filtration, and pressure are one system</h2>

      <h3 style={H3}>4.1 Exchange rate is the control variable</h3>
      <p style={P}>
        If the boundary layer is the target, what matters is how often the air at the leaf is
        replaced. That is a rate, not a setpoint — and it should be scheduled against the transition
        rather than triggered by an RH threshold. An RH-triggered fan is structurally late: by the
        time bulk RH crosses a threshold, the boundary layer has been sitting saturated for minutes.
      </p>

      <h3 style={H3}>4.2 Filtration is per exchange</h3>
      <p style={P}>
        Filtering the <em>supply</em> holds the space at positive pressure and prevents ingress at the
        seams rather than cleaning up afterwards. That is the correct inversion for pest exclusion —
        you cannot filter a zipper. But it creates a dependency:{" "}
        <strong>positive pressure is only positive while supply exceeds exhaust.</strong>
      </p>

      <h3 style={H3}>4.3 The failure mode we measured</h3>
      <Table
        head={["Run", "Supply headroom", "Δ RH", "Δ VPD"]}
        rows={[
          ["1", '8" supply at ~4/10', "+1.5 points", "−0.03 kPa"],
          ["2", '8" supply raised toward 10/10', "−0.6 points", "+0.01 kPa"],
        ]}
      />
      <p style={P}>
        The sign flipped when supply headroom was restored. In run 1 the booster&rsquo;s exhaust
        exceeded what supply could replace; the operator reports the tent visibly drawing in —
        negative pressure — and raised supply mid-run to stop it.
      </p>
      <Callout title="The actual harm is not the RH">
        A booster without supply headroom inverts the pressure gradient and pulls unfiltered room air
        through every seam and zipper — precisely the failure the intake filter exists to prevent. The
        RH penalty is a symptom. We did not measure that inversion, because there is no pressure
        sensor in the space. That gap is the point.
      </Callout>

      <h2 style={H2}>5. What to instrument</h2>
      <ol style={{ ...UL, listStyleType: "decimal" }}>
        <li>
          <strong>Room / lung air temperature and RH.</strong> Every tent&rsquo;s supply air is
          conditioned by the room. If the room is unmeasured, every tent reading is partly a room
          reading with an unknown offset.
        </li>
        <li>
          <strong>Leaf surface temperature (infrared).</strong> The variable that decides
          condensation.
        </li>
        <li>
          <strong>Differential pressure across the envelope.</strong> The only instrument that detects
          the inversion in §4.3. A crude ±50 Pa switch would have caught run 1.
        </li>
        <li>
          <strong>Canopy air speed.</strong> The direct proxy for boundary-layer conductance.
        </li>
        <li>
          <strong>Bulk RH / VPD.</strong> Keep it as the sanity metric — but do not tune a
          boundary-layer intervention against it.
        </li>
      </ol>

      <h2 style={H2}>6. A control pattern</h2>
      <ol style={{ ...UL, listStyleType: "decimal" }}>
        <li>
          <strong>Schedule the supply ramp against the transition.</strong> Raise pressure before
          lights-off, not in response to RH.
        </li>
        <li>
          <strong>Boost exhaust only during the cooling transition</strong>, and only with supply
          headroom already established.
        </li>
        <li>
          <strong>One booster per enclosure, on its own transition.</strong> Enclosures in anti-phase
          never contend for exhaust.
        </li>
        <li>
          <strong>Fail-high on supply, fail-off on exhaust.</strong> Deliberately opposite
          conventions. A supply fan that stops while exhaust runs produces the inversion; a supply fan
          that pegs open merely over-pressurises, which is the safe direction.
        </li>
        <li>
          <strong>Never automate a loop you cannot measure.</strong> It will look like it is working
          right up until it is not.
        </li>
        <li>
          <strong>Bound the duty cycle in code, not in intent.</strong> Hard caps, minimum off times,
          and a per-transition budget derived from a log — so a restart cannot reset it.
        </li>
      </ol>

      <h2 style={H2}>7. What is new here, and what is not</h2>
      <p style={P}>
        <strong>Not new:</strong> that powdery mildews colonise the leaf surface and depend on leaf
        microclimate; that they germinate across a wide humidity range without free water; that the
        humidity response is non-monotonic; that still air favours them. This is established plant
        pathology and boundary-layer physics, published decades ago.
      </p>
      <p style={P}>
        <strong>What we believe is useful here:</strong> the operational synthesis for a sealed,
        positively pressurised, filtered enclosure — treating the <em>transition</em> as the managed
        event, <em>time-in-band</em> as the exposure variable, <em>air exchange as a scheduled
        rate</em>, and <em>supply headroom as a precondition for exhaust</em> rather than a separate
        concern.
      </p>
      <p style={P}>
        <strong>What we have not established:</strong> whether these interventions measurably reduce
        disease incidence in this crop and system. We have one tent, one season, and no pressure
        instrumentation. Every claim about control benefit above is a hypothesis consistent with the
        literature and our measurements — not a trial result. We would rather say that plainly than
        overclaim.
      </p>

      <h2 style={H2}>References</h2>
      <ol style={{ ...UL, listStyleType: "decimal" }}>
        <li>
          Carroll, J. E., and W. F. Wilcox. 2003. &ldquo;Effects of Humidity on the Development of
          Grapevine Powdery Mildew.&rdquo; <em>Phytopathology</em> 93(9): 1137–1144.
          doi:10.1094/PHYTO.2003.93.9.1137. PMID 18944098.
        </li>
        <li>
          University of California Statewide IPM Program. &ldquo;Grape Powdery Mildew.&rdquo;{" "}
          <a
            href="https://ipm.ucanr.edu/agriculture/grape/powdery-mildew/"
            style={{ color: "#34D399" }}
          >
            ipm.ucanr.edu/agriculture/grape/powdery-mildew/
          </a>
        </li>
        <li>
          &ldquo;Pathogens and Molds Affecting Production and Quality of <em>Cannabis sativa</em>{" "}
          L.&rdquo; 2019. <em>Frontiers in Plant Science</em> 10: 1120. doi:10.3389/fpls.2019.01120.
          PMID 31681341.
        </li>
      </ol>
      <p style={{ ...P, fontSize: "0.9rem", color: "#94A3B8" }}>
        <strong>Caveat on extrapolation:</strong> references 1 and 2 concern grapevine powdery mildew
        (<em>Uncinula necator</em>). Reference 3 establishes <em>Golovinomyces</em> as the cannabis
        pathogen but does not supply a comparable humidity-response curve. The response shape is
        therefore transferred across species and should be treated as a working hypothesis until a
        cannabis-specific dose–response is available.
      </p>

      <p style={{ ...P, fontSize: "0.85rem", color: "#6b7089", marginTop: "2rem" }}>
        VPD convention used throughout: Magnus form, e<sub>s</sub>(T) = 0.61078 · exp(17.27·T /
        (T + 237.3)) kPa at T in °C. A:iX Core is a sovereign edge cultivation control system. This
        note documents the reasoning behind its transition-based air-exchange control and describes
        instrumentation the current installation does not yet have. It is not a disease-control
        guarantee, and it is not a substitute for scouting.
      </p>
    </article>
  )
}
