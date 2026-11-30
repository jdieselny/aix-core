# The Boundary Layer Problem

**Why the day-to-night transition — not average VPD — decides powdery mildew outcomes in sealed, filtered grow spaces**

A:iX Core Applied Note · AN-002 · 28 November 2026
J Diesel NY, LLC · Agent-In-Garden program

---

## Abstract

Indoor cultivators manage powdery mildew with bulk air measurements: relative humidity, vapour pressure deficit, leaf temperature offset, DLI. These are useful numbers and they are the wrong instrument for this particular problem. Powdery mildew colonises the **leaf surface**, and the leaf surface maintains a microclimate that bulk sensors do not sample and cannot infer: a boundary layer of still air, humidified by transpiration, cooled by radiation to nearby cold surfaces, and routinely at or near saturation while the room probe reads a comfortable 65%.

This note makes four claims.

1. **Bulk VPD is a proxy, and a weak one at the leaf.** A leaf can be condensing water at 68 °F and 68% RH, because condensation depends on leaf temperature crossing the *dew point*, not on room RH approaching 100%.
2. **The dangerous exposure is a transition, not an average.** When a lamp goes out, air temperature falls and RH rises. Most of that RH rise involves no water being added at all — it is the air losing capacity. A space therefore sweeps *through* the humidity band most favourable to germination on its way to the top of the spike.
3. **Air exchange, filtration, and positive pressure are one control, not three.** Exchange rate sets how fast the boundary layer is replaced. Filtration determines what the replacement air carries. Pressure determines whether the replacement air comes through the filter or through the zipper.
4. **You cannot automate what you do not measure.** The measured effect of an exhaust booster on bulk RH is small — we measured roughly 0.6 RH points — and that number may badly understate its effect at the leaf. Bulk RH is the wrong instrument with which to judge a boundary-layer intervention.

The mechanisms in §2 and §4 are established plant pathology and boundary-layer physics. What we believe is new is the **operational pattern**: scheduling air exchange against the transition rather than against an RH threshold, and instrumenting leaf-side rather than room-side. We state that distinction explicitly in §8 rather than claiming novelty for science that predates us.

---

## 1. What the standard measurements do and do not tell you

A modern grow controller typically reports:

| Measurement | What it is | What it is not |
|---|---|---|
| Air temperature | Bulk air, one point, usually mid-canopy or wall-mounted | Leaf temperature |
| Relative humidity | Water vapour as a fraction of saturation **at that air temperature** | Humidity in the still air against the leaf |
| VPD | Saturation deficit of the bulk air | The vapour pressure gradient the leaf actually experiences |
| DLI | Integrated photons per day | Anything about the boundary layer |
| Leaf temperature offset (if present) | Usually an *assumed* offset, rarely measured | A real leaf surface thermometer reading |

Every one of these is a **room-scale** quantity. The pathogen operates at **millimetre scale**. Between the two sits a layer of unstirred air whose resistance to vapour transport is comparable to the stomata's own, and whose temperature is set by radiative exchange with whatever the leaf can "see" — often a cold exterior wall in a retrofit space.

That gap is the subject of this note.

---

## 2. Three reasons a leaf is wetter than your sensor says

### 2.1 Condensation depends on dew point, not on RH

Water condenses on a surface when that surface falls below the **dew point** of the air touching it. It does not require room RH near 100%. The dew point is fixed by how much water the air actually holds; the surface temperature is a separate variable entirely.

Computed from our own Night Tent readings:

| Air temp | RH | Dew point | Margin |
|---|---|---|---|
| 78.7 °F | 48% | 57.1 °F | 21.6 °F |
| 72.0 °F | 55% | 55.0 °F | 17.0 °F |
| 68.0 °F | 68% | 57.1 °F | **10.9 °F** |
| 66.0 °F | 73% | 57.1 °F | **8.9 °F** |

At 68 °F and 68% RH — a reading most cultivators would call comfortably dry — the air is only 11 °F above its dew point. A leaf with a clear radiative view of a cold wall can lose 11 °F. The room probe still reads 68%.

### 2.2 Radiative cooling runs the leaf below air temperature

When the lamp goes out, radiant load disappears but the leaf still radiates to its surroundings. If the surrounding surfaces are colder than the leaf — a masonry wall in an older building, glazing on a winter night, an unheated lung room — the leaf's temperature settles **below** air temperature.

Holding the same absolute moisture, the air at the leaf's surface then reads:

| Leaf temp | RH at leaf | VPD at leaf | Condensing? |
|---|---|---|---|
| 68.0 °F | 68% | 0.75 kPa | no |
| 66.0 °F | 73% | 0.59 kPa | no |
| 64.0 °F | 78% | 0.45 kPa | no |
| 62.0 °F | 84% | 0.31 kPa | no |
| 60.0 °F | 90% | 0.18 kPa | no |
| 58.0 °F | 97% | 0.06 kPa | no |
| 56.0 °F | 100% | 0.00 kPa | **YES** |

A 10 °F radiative depression is not exotic in a sealed tent against an exterior wall. At that point the leaf films over while the room reports a comfortable 68%.

**Practical consequence:** a leaf-surface infrared thermometer is worth more than a second air probe. It is the only cheap instrument that measures the variable that actually decides condensation.

### 2.3 The boundary layer is its own climate

Even with zero temperature difference, water vapour leaving the stomata accumulates in the still millimetre of air against the leaf. In moving air that layer is thin and continuously replaced. In still air it thickens until the resistance to diffusion becomes substantial, and the local humidity climbs toward saturation.

This is ordinary boundary-layer mass transfer, not a controversial claim. It is also, almost certainly, the reason extension guidance for powdery mildew has always emphasised **air circulation and avoiding still, sheltered spots** alongside humidity management. The mechanism behind that advice is the boundary layer, and it is the part that a bulk RH setpoint cannot express.

The operational upshot is important and slightly counter-intuitive:

> A fan may barely move the number on your RH sensor, and still be doing the most valuable thing in the room — replacing the air against the leaf before it saturates.

---

## 3. The transition is the exposure

### 3.1 Most of the RH spike is arithmetic, not transpiration

Take our Night Tent at lights-on steady state: **78.7 °F / 47.5% RH**, absolute moisture **1.591 kPa**.

Cool that same air to 68 °F **with no water added at all**:

| Target temp | RH if nothing is added | VPD |
|---|---|---|
| 76 °F | 51.9% | 1.47 |
| 74 °F | 55.5% | 1.28 |
| 72 °F | 59.4% | 1.09 |
| 70 °F | 63.6% | 0.91 |
| 68 °F | **68.1%** | 0.75 |
| 66 °F | **72.9%** | 0.59 |

That is a **+20.6 point RH swing from temperature change alone.** In our measured data the absolute moisture actually *fell slightly* across the transition (1.591 → 1.403 kPa). The spike is the air losing capacity, not the plants releasing water.

This matters for control design: **you cannot fix a capacity problem by removing water alone.** A fan removing water fights the arithmetic. A fan replacing the boundary layer sidesteps it.

### 3.2 Powdery mildew responds to humidity in a hump, not a ramp

The single most useful citation here is Carroll & Wilcox (2003), who studied grapevine powdery mildew (*Uncinula necator*) at 25 ± 2 °C across 39–98% RH:

- Germination frequency rose **linearly** with humidity up to about **84% RH**.
- Above a mean of roughly **87% RH**, germination frequency **fell sharply**.
- Disease incidence and severity peaked near **85% RH**, then plateaued or declined.
- VPD was a **slightly better predictor** than RH of disease development and sporulation.

Two consequences follow, and both cut against common practice.

**First: "higher RH is worse" is false at the top end.** Supersaturated air is not the optimum; the optimum sits in a band. A tent that spikes to 95% RH has passed *through* the worst region and out the other side.

**Second: the exposure variable is time-in-band, not peak value.** A transition that climbs from 55% to 95% spends a finite number of minutes between 70% and 87%. That transit is the exposure window. Two spaces with identical peak RH can have very different exposure simply because one crossed the band faster.

This reframes the control objective:

> Do not ask "how high did RH get?" Ask "how long did the leaf spend in the favourable band, and how still was the air while it did?"

### 3.3 Our measured transition

Night Tent, measured 28 November 2026:

```
17:55   67.0 °F  56.5%   VPD 0.98    dark
18:08   69.2 °F  56.6%   VPD 1.06    lamps on
18:48   77.4 °F  48.2%   VPD 1.67
19:13   78.2 °F  47.3%   VPD 1.74    steady
```

The morning event is this curve run backwards, compressed into roughly an hour. A VPD round trip of **0.96 → 1.74 → 0.96 kPa** every 24 hours, every day of flower.

Note which direction is dangerous. The **warming** transition (lamps on) drives VPD *up*, away from the condensation risk, and is essentially self-protecting. The **cooling** transition drives VPD *down* through the favourable band and toward the dew point. Only one of the two daily transitions needs managing — which is why "manage VPD" as a round-the-clock setpoint misses the structure of the problem entirely.

---

## 4. Air exchange, filtration, and pressure are one system

### 4.1 Exchange rate is the control variable

If the boundary layer is the target, then the thing that matters is **how often the air at the leaf is replaced**. That is a rate, not a setpoint. It should be specified in air changes per hour against the tent volume, and it should be *scheduled against the transition* rather than triggered by an RH threshold.

An RH-triggered fan is structurally late: by the time bulk RH crosses a threshold, the transition is already underway and the boundary layer has already been sitting saturated for minutes.

### 4.2 Filtration is per exchange, not per day

Every exchange admits air. Filtering the *supply* rather than the *exhaust* means the space is held at positive pressure and particulate ingress is prevented at the seams, rather than being cleaned up after the fact. This is the standard cleanroom inversion, and it is the correct one for a pest-exclusion strategy: you cannot filter a zipper.

But it creates a dependency that is easy to miss:

> Positive pressure is only positive while supply exceeds exhaust. Add exhaust without adding supply headroom and the filter stops being the path of least resistance.

### 4.3 The failure mode we measured

Two supervised runs on the same Night Tent, one exhaust booster on the scrubber, five minutes each:

| Run | Supply headroom | Δ RH | Δ VPD |
|---|---|---|---|
| 1 | 8" supply at ~4/10 | **+1.5 points** | −0.03 kPa |
| 2 | 8" supply raised toward 10/10 | **−0.6 points** | +0.01 kPa |

**The sign flipped when supply headroom was restored.** In run 1, the booster's exhaust exceeded what the supply could replace; the operator reports the tent visibly drawing in — negative pressure — and the supply was raised mid-run to stop it.

That is the important finding, and it is not about RH at all. **A booster running without supply headroom is not merely ineffective; it inverts the pressure gradient and pulls unfiltered room air through every seam and zipper** — precisely the failure the intake filter exists to prevent. The RH penalty is a symptom. The pressure inversion is the actual harm.

We did not measure that inversion, because there is no pressure sensor in the space. The operator observed it. That is a gap this note exists to name.

---

## 5. What to instrument

Ranked by information per dollar, for this specific problem:

1. **Room/lung air temperature and RH.** Cheap, and currently missing here. Every tent's supply air is conditioned by the room; if the room is not measured, every tent reading is partly a room reading with an unknown offset.
2. **Leaf surface temperature (infrared).** The variable that decides condensation. An IR spot thermometer in the canopy beats a second air probe.
3. **Differential pressure across the envelope.** The only instrument that can detect the inversion described in §4.3. Even a crude ±50 Pa gauge with a switch output would have caught run 1.
4. **Canopy air speed.** The direct proxy for boundary-layer conductance. Cheap vane or hot-wire at canopy height.
5. **Bulk RH/VPD.** Keep it — it is the regulatory and sanity metric — but treat it as a proxy, and do not tune a boundary-layer intervention against it.

Note that items 2–4 are all **leaf-side** measurements. The industry's instrumentation is almost entirely room-side. That asymmetry is the gap.

---

## 6. A control pattern

Derived from the above, not asserted as universal:

1. **Schedule the supply ramp against the transition.** Raise supply pressure *before* lights-off, not in response to RH. A fan needs seconds to spin up; a transition needs minutes of headroom.
2. **Boost exhaust only during the cooling transition**, and only with supply headroom already established. Warming transitions need no help and are made worse by drying the air further.
3. **One booster per enclosure, on its own transition.** Enclosures in anti-phase (one dark at 06:00, one at 18:00) never contend for exhaust, and each develops its own local problem.
4. **Fail-high on supply, fail-off on exhaust.** These are deliberately opposite conventions. A supply fan that stops while exhaust runs produces the inversion. A supply fan that pegs open merely over-pressurises, which is the safe direction — air leaves through the filter path.
5. **Never automate a loop you cannot measure.** A control loop around an unmeasured variable is a loop around a guess; it will look like it is working right up until it is not.
6. **Bound the duty cycle in code, not in intent.** A stuck-booster is a pressure event. Hard caps, minimum off times, and a per-transition budget enforced by the controller — with the budget derived from a log, so a restart cannot reset it.

---

## 7. What we measured, and how

Field data underlying §3.3 and §4.3, all from a single Night Tent in a 14×9 ft grow room:

- Temperature, RH, and derived VPD at 15–30 s cadence from a Bluetooth sensor in the canopy, logged continuously.
- Two supervised five-minute exhaust-booster runs, with relay state verified by read-back from the power distribution unit rather than inferred from the command.
- Supply fan setting reported by the operator; **it is not instrumented and there is no pressure sensor**, which is the central limitation.

The psychrometric arithmetic in §2 and §3.1 is reproducible from the tables; the VPD convention used throughout is the standard Magnus form with saturation vapour pressure in kPa at temperature *T* in °C:

```
e_s(T) = 0.61078 · exp( 17.27·T / (T + 237.3) )
VPD    = e_s(T) · (1 − RH/100)
```

---

## 8. What is new here, and what is not

**Not new:** that powdery mildews colonise the leaf surface and depend on leaf microclimate; that they germinate across a wide humidity range without free water; that humidity response is non-monotonic; that still air favours them. This is established plant pathology and boundary-layer physics, published decades ago.

**What we believe is useful here:** the operational synthesis for a *sealed, positively pressurised, filtered* enclosure —

- treating the **transition** as the managed event and the **average** as a diagnostic,
- treating **time-in-band** rather than peak RH as the exposure variable,
- specifying **air exchange as a scheduled rate** rather than an RH-triggered response,
- and recognising that **supply headroom is a precondition for exhaust**, not a separate concern.

**What we have not established:** whether these interventions measurably reduce disease incidence in this specific crop and system. We have one tent, one season, and no pressure instrumentation. Every claim above about control benefit is a hypothesis consistent with the literature and our measurements — not a trial result.

We would rather say that plainly than overclaim. The cultivators who get this right will be the ones who measure leaf-side, not the ones who quote the tightest VPD setpoint.

---

## References

1. Carroll, J. E., and W. F. Wilcox. 2003. "Effects of Humidity on the Development of Grapevine Powdery Mildew." *Phytopathology* 93(9): 1137–1144. doi:10.1094/PHYTO.2003.93.9.1137. PMID 18944098.
2. University of California Statewide IPM Program. "Grape Powdery Mildew." https://ipm.ucanr.edu/agriculture/grape/powdery-mildew/ — notes that free moisture from fog, dew, or rain triggers ascospore release, that conidial sporulation follows primary infection by 7–10 days, and that moderate temperatures of roughly 70–85 °F favour development.
3. "Pathogens and Molds Affecting Production and Quality of *Cannabis sativa* L." 2019. *Frontiers in Plant Science* 10: 1120. doi:10.3389/fpls.2019.01120. PMID 31681341 — identifies powdery mildew caused by *Golovinomyces* as the major foliar pathogen of indoor *Cannabis*.

**Caveat on extrapolation:** references 1 and 2 concern grapevine powdery mildew (*Uncinula necator* / *Erysiphe necator*). Reference 3 establishes *Golovinomyces* as the cannabis pathogen but does not supply a comparable humidity-response curve for it. The humidity-response *shape* is therefore transferred across species and should be treated as a working hypothesis until a cannabis-specific dose–response is available.

---

*A:iX Core is a sovereign edge cultivation control system. This note documents the reasoning behind its transition-based air-exchange control and describes instrumentation the current installation does not yet have. It is not a disease-control guarantee, and it is not a substitute for scouting.*
