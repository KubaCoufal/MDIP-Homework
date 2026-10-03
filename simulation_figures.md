---
title: "Project Hail Mary — Trajectory, Time Dilation, and Fuel Simulation Figures"
format_version: "1.1"
last_updated: "2026-10-03"
purpose: "Machine-readable reference for book/film/physics simulation and presentation."
units:
  distance: "light_year"
  acceleration: "m/s^2"
  velocity: "fraction_of_c"
  time: "julian_year"
  mass: "kg"
  mass_flow: "kg/s"
---

# Project Hail Mary — Simulation Figures

## Status labels

```yaml
status_labels:
  BOOK_CANON: "Explicitly stated or directly established in Andy Weir's novel."
  FILM_CANON: "Explicitly spoken or clearly shown in the 2026 film."
  FILM_VISUAL_TRANSCRIPTION: "Transcribed from an on-screen film display; frame verification recommended."
  PHYSICS_DERIVED: "Calculated from stated inputs using the equations documented in this file."
  INFERRED: "Derived from canonical/visual inputs but not directly stated."
  APPROXIMATE: "Rounded or narration-level value."
  NEEDS_FRAME_CHECK: "Secondary transcription found, but exact finished-film frame should be checked before publication."
```

## Constants

```yaml
constants:
  c_m_s: 299792458
  standard_g_m_s2: 9.80665
  light_year_m: 9460730472580800
  julian_year_s: 31557600
```

# Source registry

Page numbers vary by edition, so the novel is referenced by chapter.

```yaml
sources:

  book_ch5_ship_and_fuel:
    type: "primary"
    work: "Andy Weir, Project Hail Mary"
    locator:
      chapter: 5
    supports:
      - "100,000 kg design ship mass"
      - "2,000,000 kg Astrophage required for Earth -> Tau Ceti"
    note: >
      Xi states that a one-hundred-thousand-kilogram ship would require
      two million kilograms of Astrophage to reach Tau Ceti.

  book_ch22_dry_mass:
    type: "primary"
    work: "Andy Weir, Project Hail Mary"
    locator:
      chapter: 22
    supports:
      - "Hail Mary dry mass around 100,000 kg"
    note: >
      Grace explicitly describes the ship as having a dry mass around
      100,000 kilograms while evaluating a methane-engine contingency.

  book_ch25_return:
    type: "primary"
    work: "Andy Weir, Project Hail Mary"
    locator:
      chapter: 25
    supports:
      - "Earth -> Tau Ceti took 3 years 9 months ship time"
      - "Outbound acceleration stated as constant 1.5 g"
      - "Earth experienced about 13 years"
      - "Return tank capacity after losses = 1.33 million kg"
      - "Return course stated as constant 0.9 g"
      - "Return ship time stated as 5.5 years"
      - "Original nine fuel bays; three unavailable after damage/contamination"
      - "Later refuel = 2.2 million kg, 200,000 kg more than departure"
    note: >
      This chapter directly confirms the return scenario and also implies
      that the Hail Mary departed Earth with 2.0 million kg of Astrophage.

  film_initial_mission_dialogue:
    type: "primary"
    work: "Project Hail Mary (2026 film)"
    locator:
      approximate_timestamp_standard_cut: "00:25:27-00:26:23"
    supports:
      - "two million kg Astrophage mission requirement"
      - "Tau Ceti distance = 11.9 ly"
    note: "Timestamp varies slightly by release/version."

  film_low_fuel_screen:
    type: "primary_plus_secondary_transcription"
    work: "Project Hail Mary (2026 film)"
    locator:
      approximate_timestamp_standard_cut: "00:06:26-00:06:35"
    supports:
      - "11,581 kg fuel remaining"
      - "6.04 g/s fuel consumption"
    verification:
      fuel_remaining_kg: "supported by subtitle/localized-screen transcription"
      fuel_consumption_g_s: "secondary frame transcription; NEEDS_FRAME_CHECK"
    secondary_reference:
      title: "Grace's whiteboard calculation"
      platform: "Reddit / r/ProjectHailMary"
      date: "2026-07-07"
    note: >
      The 11,581 kg value is also present in localized subtitle material.
      The 6.04 g/s figure is currently supported by a community frame
      transcription and should be checked directly against the finished-film frame.

  film_fuel_bay_damage:
    type: "primary"
    work: "Project Hail Mary (2026 film)"
    locator:
      timestamp_2160p_subtitle_reference:
        bay_12_jettison: "01:51:48.560-01:51:52.034"
        bay_11_jettison: "01:52:14.256-01:52:18.589"
    supports:
      - "port fuel tank compartment 12 jettisoned"
      - "port fuel tank compartment 11 jettisoned"
    note: "Exact timestamp shifts by several seconds between releases."

  film_return_time:
    type: "primary"
    work: "Project Hail Mary (2026 film)"
    locator:
      timestamp_2160p_subtitle_reference: "02:17:40.451-02:17:46.488"
    supports:
      - "Journey to Earth will take 4 years, 2 months and 11 days"
    note: "Exact timestamp shifts slightly between releases."
```

# Common mission figures

```yaml
mission:
  origin: "Earth"
  destination: "Tau Ceti"

  distance_ly:
    value: 11.9
    status:
      - BOOK_CANON
      - FILM_CANON
    sources:
      - book_ch25_return
      - film_initial_mission_dialogue

  nominal_book_acceleration_text:
    value: "1.5 g"
    status:
      - BOOK_CANON
    source: book_ch25_return

  nominal_simulation_acceleration_m_s2:
    value: 15.0
    status:
      - PHYSICS_DERIVED
      - APPROXIMATE
    note: >
      Useful rounded simulation interpretation of the book's stated 1.5 g.
      It is not exactly 1.5 standard g.

  literal_1_5g_acceleration_m_s2:
    value: 14.709975
    status:
      - PHYSICS_DERIVED
    derived_from: "1.5 * 9.80665"
```

# Hail Mary book mass figures

```yaml
hail_mary_book_mass:
  design_ship_mass_kg:
    value: 100000
    status:
      - BOOK_CANON
    source: book_ch5_ship_and_fuel

  dry_mass_kg:
    value: 100000
    status:
      - BOOK_CANON
      - APPROXIMATE
    source: book_ch22_dry_mass
    note: "Chapter 22 explicitly says dry mass is around 100,000 kg."

  departure_astrophage_mass_kg:
    value: 2000000
    status:
      - BOOK_CANON
    sources:
      - book_ch5_ship_and_fuel
      - book_ch25_return

  departure_wet_mass_kg:
    value: 2100000
    status:
      - PHYSICS_DERIVED
    derived_from: "100000 + 2000000"

  departure_wet_to_dry_mass_ratio:
    value: 21.0
    status:
      - PHYSICS_DERIVED
```

# Book outbound trajectory

```yaml
book_outbound:
  distance_ly:
    value: 11.9
    status:
      - BOOK_CANON
    source: book_ch25_return

  acceleration_text:
    value: "1.5 g"
    status:
      - BOOK_CANON
    source: book_ch25_return

  ship_time_text:
    value: "3 years 9 months"
    years_decimal: 3.75
    status:
      - BOOK_CANON
    source: book_ch25_return

  earth_time_text:
    value: "something like thirteen years"
    years_decimal_approx: 13.0
    status:
      - BOOK_CANON
      - APPROXIMATE
    source: book_ch25_return

  physics_using_15_m_s2:
    ship_time_years:
      value: 3.840649087
      status:
        - PHYSICS_DERIVED
    earth_frame_time_years:
      value: 13.105578577
      status:
        - PHYSICS_DERIVED
    peak_velocity_c:
      value: 0.995361913
      status:
        - PHYSICS_DERIVED
    peak_gamma:
      value: 10.395
      status:
        - PHYSICS_DERIVED
        - APPROXIMATE
    assumptions:
      - "distance = 11.9 ly"
      - "constant proper acceleration = 15.0 m/s^2"
      - "accelerate for half the distance"
      - "instantaneous flip"
      - "decelerate for half the distance"
      - "no coast phase"

  physics_using_exact_1_5_standard_g:
    acceleration_m_s2: 14.709975
    ship_time_years:
      value: 3.893493593
      status:
        - PHYSICS_DERIVED
    earth_frame_time_years:
      value: 13.128235164
      status:
        - PHYSICS_DERIVED
    peak_velocity_c:
      value: 0.995195060
      status:
        - PHYSICS_DERIVED
```

# Book stated 3 years 9 months consistency check

```yaml
book_3y9m_consistency:
  target_ship_time_years: 3.75
  distance_ly: 11.9

  required_constant_proper_acceleration_m_s2:
    value: 15.519446636
    status:
      - PHYSICS_DERIVED

  required_constant_proper_acceleration_standard_g:
    value: 1.582543135
    status:
      - PHYSICS_DERIVED

  comparison:
    book_stated_acceleration_g: 1.5
    exact_1_5g_ship_time_years: 3.893493593
    rounded_15_m_s2_ship_time_years: 3.840649087

  presentation_note: >
    A symmetric 11.9-ly trip completed in exactly 3.75 years of ship proper
    time would require about 15.52 m/s^2, or 1.583 standard g. Therefore the
    book's "3 years 9 months" does not exactly match either literal 1.5 g
    or the rounded 15 m/s^2 interpretation.
```

# Ideal photon-rocket model

```yaml
ideal_photon_rocket_model:
  status:
    - PHYSICS_DERIVED

  assumptions:
    - "Astrophage consumed mass is converted to photon energy with 100% efficiency."
    - "All thrust photons are perfectly collimated opposite the desired thrust direction."
    - "No energy is lost as waste heat, sideways radiation, machinery losses, or unused exhaust."
    - "Dry mass remains fixed except for fuel consumption."
    - "Acceleration/deceleration flip is instantaneous for trajectory calculations."

  equations:
    instantaneous_thrust: "F = mdot * c"
    instantaneous_proper_acceleration: "a = mdot * c / m"
    photon_rocket_mass_ratio: "m_initial / m_final = exp(delta_rapidity)"
    half_trip_position: "x_half = (c^2/a) * (cosh(phi_peak) - 1)"
    peak_speed: "v/c = tanh(phi_peak)"

  caveat: >
    This is the theoretical best-case propulsion model. If the real engine
    converts less than 100% of consumed Astrophage mass-energy into perfectly
    rearward thrust light, the required fuel mass is larger than the values
    calculated here. Therefore the calculated fuel gaps are optimistic lower bounds.
```

# Physics-corrected outbound fuel

```yaml
physics_corrected_outbound:
  inputs:
    distance_ly: 11.9
    dry_mass_kg: 100000
    proper_acceleration_m_s2: 15.0

  peak_rapidity:
    value: 3.032139345
    status:
      - PHYSICS_DERIVED

  required_total_mass_ratio:
    value: 430.212249173
    status:
      - PHYSICS_DERIVED

  required_wet_mass_kg:
    value: 43021224.917
    status:
      - PHYSICS_DERIVED

  required_fuel_mass_kg:
    value: 42921224.917
    status:
      - PHYSICS_DERIVED

  book_fuel_mass_kg: 2000000

  book_fuel_shortfall_factor:
    value: 21.460612
    definition: "required_fuel_mass / book_fuel_mass"
    status:
      - PHYSICS_DERIVED

  trajectory:
    ship_time_years: 3.840649087
    earth_frame_time_years: 13.105578577
    peak_velocity_c: 0.995361913
```

# Real physics constrained to the book's outbound fuel

```yaml
physics_with_book_outbound_fuel:
  inputs:
    dry_mass_kg: 100000
    fuel_mass_kg: 2000000
    total_mass_ratio: 21.0
    ideal_photon_rocket: true

  maximum_symmetric_peak_velocity_c:
    value: 0.909090909
    status:
      - PHYSICS_DERIVED

  approximate_15_m_s2_accelerate_coast_decelerate_solution:
    ship_time_years:
      value: 6.57
      status:
        - PHYSICS_DERIVED
        - APPROXIMATE
    earth_frame_time_years:
      value: 13.90
      status:
        - PHYSICS_DERIVED
        - APPROXIMATE
```

# Book damaged return scenario

```yaml
book_damaged_return:
  source: book_ch25_return

  available_fuel_capacity_kg:
    value: 1330000
    status:
      - BOOK_CANON

  stated_acceleration_g:
    value: 0.9
    status:
      - BOOK_CANON

  stated_acceleration_m_s2:
    value: 8.825985
    status:
      - PHYSICS_DERIVED

  stated_ship_time_years:
    value: 5.5
    status:
      - BOOK_CANON

  relativistic_trajectory_check:
    calculated_ship_time_years:
      value: 5.518059131
      status:
        - PHYSICS_DERIVED
    calculated_earth_frame_time_years:
      value: 13.886837804
      status:
        - PHYSICS_DERIVED
    calculated_peak_velocity_c:
      value: 0.988197117
      status:
        - PHYSICS_DERIVED
    note: >
      The stated 5.5-year ship time is very close to the relativistic
      constant-0.9-g trajectory result of about 5.518 years.

  ideal_photon_rocket_fuel_check:
    dry_mass_kg: 100000
    required_total_mass_ratio:
      value: 168.450128798
      status:
        - PHYSICS_DERIVED
    required_fuel_mass_kg:
      value: 16745012.880
      status:
        - PHYSICS_DERIVED
    available_fuel_kg: 1330000
    fuel_shortfall_factor:
      value: 12.590235
      definition: "required_fuel / available_fuel"
      status:
        - PHYSICS_DERIVED
    fuel_shortfall_kg:
      value: 15415012.880
      status:
        - PHYSICS_DERIVED

  presentation_note: >
    The book's 0.9-g / 5.5-year return travel time is consistent with
    relativistic kinematics, but 1.33 million kg of fuel is not consistent
    with an ideal photon-rocket mass budget. About 16.75 million kg of fuel
    would be required for a 100,000 kg dry ship, roughly 12.6 times the
    stated available fuel. Any non-ideal propulsion efficiency increases
    the required fuel further.
```

# Film low-fuel screen and inferred ship mass

```yaml
film_low_fuel_mass_inference:
  source: film_low_fuel_screen

  fuel_remaining_kg:
    value: 11581
    status:
      - FILM_VISUAL_TRANSCRIPTION

  fuel_consumption_g_s:
    value: 6.04
    status:
      - FILM_VISUAL_TRANSCRIPTION
      - NEEDS_FRAME_CHECK

  fuel_consumption_kg_s:
    value: 0.00604
    status:
      - PHYSICS_DERIVED

  acceleration_m_s2:
    value: 15.0
    status:
      - INFERRED
      - APPROXIMATE
    note: >
      Used as the acceleration associated with Grace's early calculation /
      book-like 1.5-g regime. Confirm exact film-frame context before treating
      this as a simultaneous screen value.

  ideal_photon_rocket_instantaneous_mass_equation:
    value: "m = mdot * c / a"
    status:
      - PHYSICS_DERIVED

  inferred_current_total_ship_mass_kg:
    value: 120716.430
    status:
      - INFERRED
      - PHYSICS_DERIVED

  inferred_nonfuel_mass_kg:
    value: 109135.430
    status:
      - INFERRED
      - PHYSICS_DERIVED

  inferred_nonfuel_mass_tonnes:
    value: 109.135
    status:
      - INFERRED
      - PHYSICS_DERIVED

  recommended_film_empty_mass_proxy_kg:
    value: 109000
    status:
      - INFERRED
      - APPROXIMATE

  comparison_to_book_dry_mass:
    book_dry_mass_kg: 100000
    difference_kg:
      value: 9135.430
      status:
        - PHYSICS_DERIVED
    percent_above_book:
      value: 9.135
      status:
        - PHYSICS_DERIVED

  caveat: >
    Subtracting the displayed fuel from the instantaneous total mass produces
    a non-fuel mass, not a strict engineering dry mass. It may still contain
    Grace, food, water, samples, remaining consumables, and payload. Use
    approximately 109 t as a film dry-mass proxy, not as directly stated canon.

  consistency_note: >
    Under the ideal-photon-rocket assumption, 6.04 g/s at 15 m/s^2 implies
    an instantaneous total mass of about 120.7 t. Subtracting 11.581 t of
    displayed fuel gives about 109.1 t non-fuel mass, close to the novel's
    approximately 100 t dry mass.
```

# Film damaged return scenario

```yaml
film_damaged_return:
  fuel_compartments_lost:
    value:
      - 11
      - 12
    status:
      - FILM_CANON
    source: film_fuel_bay_damage

  stated_ship_time:
    value: "4 years, 2 months and 11 days"
    status:
      - FILM_CANON
    source: film_return_time

  ship_time_years_decimal:
    value: 4.1968
    status:
      - PHYSICS_DERIVED
      - APPROXIMATE

  inferred_symmetric_proper_acceleration_g:
    value: 1.347
    status:
      - INFERRED
      - PHYSICS_DERIVED
    assumptions:
      - "distance = 11.9 ly"
      - "constant proper acceleration"
      - "accelerate half-way / decelerate half-way"
      - "no coast phase"

  inferred_peak_velocity_c:
    value: 0.99417
    status:
      - INFERRED
      - PHYSICS_DERIVED

  inferred_peak_gamma:
    value: 9.27
    status:
      - INFERRED
      - PHYSICS_DERIVED

  inferred_earth_frame_time_years:
    value: 13.26
    status:
      - INFERRED
      - PHYSICS_DERIVED
```

# Recommended simulation presets

```yaml
simulation_presets:

  BOOK_CANON:
    distance_ly: 11.9
    dry_mass_kg: 100000
    departure_fuel_mass_kg: 2000000
    acceleration_text: "1.5 g"
    canonical_ship_time_years: 3.75
    canonical_earth_time_years_approx: 13.0
    sources:
      - book_ch5_ship_and_fuel
      - book_ch22_dry_mass
      - book_ch25_return

  BOOK_RELATIVISTIC_15MS2:
    distance_ly: 11.9
    dry_mass_kg: 100000
    acceleration_m_s2: 15.0
    ship_time_years: 3.840649087
    earth_time_years: 13.105578577
    peak_velocity_c: 0.995361913

  BOOK_FULL_IDEAL_PHOTON_PHYSICS:
    distance_ly: 11.9
    dry_mass_kg: 100000
    acceleration_m_s2: 15.0
    required_fuel_mass_kg: 42921224.917
    required_wet_mass_kg: 43021224.917
    ship_time_years: 3.840649087
    earth_time_years: 13.105578577
    peak_velocity_c: 0.995361913

  BOOK_FUEL_CONSTRAINED:
    distance_ly: 11.9
    dry_mass_kg: 100000
    fuel_mass_kg: 2000000
    acceleration_m_s2: 15.0
    peak_velocity_c: 0.909090909
    ship_time_years_approx: 6.57
    earth_time_years_approx: 13.90

  BOOK_DAMAGED_RETURN_CANON:
    distance_ly: 11.9
    dry_mass_kg: 100000
    fuel_capacity_kg: 1330000
    acceleration_g: 0.9
    canonical_ship_time_years: 5.5

  BOOK_DAMAGED_RETURN_FULL_IDEAL_PHOTON_PHYSICS:
    distance_ly: 11.9
    dry_mass_kg: 100000
    acceleration_g: 0.9
    required_fuel_mass_kg: 16745012.880
    book_available_fuel_kg: 1330000
    fuel_shortfall_factor: 12.590235
    calculated_ship_time_years: 5.518059131

  FILM:
    distance_ly: 11.9
    nominal_mission_fuel_kg: 2000000
    inferred_empty_mass_proxy_kg: 109000
    empty_mass_proxy_status:
      - INFERRED
      - APPROXIMATE
    damaged_return:
      stated_ship_time: "4 years, 2 months and 11 days"
      ship_time_years_approx: 4.1968
      fuel_compartments_lost:
        - 11
        - 12
      inferred_acceleration_g: 1.347
```

# Book vs film switch

```yaml
book_vs_film_switch:
  distance_ly:
    book: 11.9
    film: 11.9

  nominal_astrophage_requirement_kg:
    book: 2000000
    film: 2000000

  empty_or_dry_mass_kg:
    book:
      value: 100000
      status:
        - BOOK_CANON
        - APPROXIMATE
      source: book_ch22_dry_mass
    film:
      value: 109000
      status:
        - INFERRED
        - APPROXIMATE
      source: film_low_fuel_mass_inference

  outbound_ship_time:
    book:
      value: "3 years 9 months"
      source: book_ch25_return
    film:
      value: null
      note: "No equally explicit outbound proper-time statement currently sourced."

  damaged_return:
    book:
      remaining_capacity_kg: 1330000
      acceleration_g: 0.9
      ship_time_years: 5.5
      source: book_ch25_return
    film:
      lost_compartments:
        - 11
        - 12
      ship_time: "4 years, 2 months and 11 days"
      source:
        - film_fuel_bay_damage
        - film_return_time
```

# Presentation-ready comparison notes

```yaml
presentation_notes:

  book_time_vs_physics:
    headline: "3 years 9 months does not exactly match 1.5 g."
    book_value_years: 3.75
    physics_exact_1_5g_years: 3.893494
    physics_15_m_s2_years: 3.840649
    acceleration_required_for_exact_book_time_m_s2: 15.519447
    acceleration_required_for_exact_book_time_g: 1.582543

  outbound_fuel_gap:
    book_fuel_kg: 2000000
    ideal_photon_required_fuel_kg: 42921224.917
    note: "Book fuel is about 21.5x too small even in the ideal best-case model."

  return_fuel_gap:
    book_available_fuel_kg: 1330000
    ideal_photon_required_fuel_kg: 16745012.880
    shortfall_factor: 12.590
    note: "Return fuel is about 12.6x too small even in the ideal best-case model."

  film_screen_internal_consistency:
    displayed_fuel_kg: 11581
    displayed_fuel_burn_g_s: 6.04
    assumed_acceleration_m_s2: 15.0
    inferred_total_mass_t: 120.716
    inferred_nonfuel_mass_t: 109.135
    book_dry_mass_t: 100.0
    note: >
      The film screen values are mutually plausible under the ideal photon-rocket
      model and imply a non-fuel mass close to the book's dry mass.
```

# Caveats

```yaml
caveats:

  - id: "outbound_fuel_gap"
    text: >
      The novel's 2,000,000 kg Astrophage load is not enough for a
      100,000 kg dry ideal photon rocket to reproduce the full 11.9 ly,
      ~15 m/s^2 accelerate-halfway/decelerate-halfway trajectory.
      The ideal requirement is about 42.92 million kg of fuel.

  - id: "return_fuel_gap"
    text: >
      The same issue exists for the book's return trip. A symmetric 0.9-g
      trajectory over 11.9 ly requires about 16.75 million kg of fuel for
      a 100,000 kg dry ideal photon rocket. The stated 1.33 million kg
      capacity is about 12.6 times too small.

  - id: "ideal_photon_rocket_is_best_case"
    text: >
      The fuel comparisons assume an ideal photon rocket: 100% conversion
      of consumed fuel mass into perfectly rearward thrust photons.
      This is the most optimistic possible case. Any inefficiency makes
      the real fuel requirement larger.

  - id: "book_time_rounding"
    text: >
      The book's 3 years 9 months is not exactly reproduced by either
      literal 1.5 standard g or by 15.0 m/s^2. Exactly 3.75 ship-years
      over 11.9 ly would require about 15.52 m/s^2 (1.583 g) under the
      symmetric constant-proper-acceleration model.

  - id: "film_mass_is_inferred"
    text: >
      The film does not explicitly state an empty mass. The approximately
      109 t value is inferred from the reported 6.04 g/s fuel consumption,
      15 m/s^2 acceleration, and 11,581 kg remaining fuel under the ideal
      photon-rocket model. Strictly, it is a non-fuel mass, not a pure
      engineering dry mass.

  - id: "film_screen_readout_verification"
    text: >
      The 11,581 kg film value has support from localized subtitle/screen
      transcription. The 6.04 g/s value is presently based on a community
      frame transcription and should be verified directly from the
      finished-film frame before the presentation is finalized.

  - id: "film_timestamps_vary"
    text: >
      Film timestamps vary by release, intro padding, and cut. Use the
      scene/dialogue identifiers as well as the timestamps when citing.
```
