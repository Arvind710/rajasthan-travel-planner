import { TravellerProfile } from "@/lib/types/traveller";
import { PlanDocument } from "@/lib/types/plan";

export default function Home() {
  const profile: TravellerProfile = {
    fundamentals: {
      travel_dates: { value: "2024-11-01 to 2024-11-15", status: "explicit" },
      date_flexibility: { value: 3, status: "explicit" },
      trip_duration: { value: 14, status: "explicit" },
      origin: { value: "New York, USA", status: "explicit" },
      entry_exit_prefs: { value: "Jaipur roundtrip", status: "explicit" },
      onward_travel: { value: "None", status: "explicit" },
    },
    party: {
      group_composition: { value: "2 adults", status: "explicit" },
      mobility: { value: "None", status: "explicit" },
      health: { value: "None", status: "explicit" },
      dietary: { value: ["veg"], status: "explicit" },
      street_food_adventurousness: { value: 3, status: "explicit" },
      languages: { value: ["English"], status: "explicit" },
      nationality: { value: "USA", status: "explicit" },
      solo_female_mode: { value: false, status: "explicit" },
      special_occasion: { value: "Honeymoon", status: "explicit" },
      prior_experience: { value: "First timer", status: "explicit" },
    },
    budget: {
      total_budget: { value: "5000 USD", status: "explicit" },
      budget_style: { value: "mixed", status: "explicit" },
      splurge_priorities: { value: ["stay"], status: "explicit" },
      comfort_bands: { value: "Standard", status: "explicit" },
      payment_prefs: { value: "Cards", status: "explicit" },
    },
    taste: {
      interest_weights: { value: { food: 8, photography: 9 }, status: "explicit" },
      iconic_offbeat_dial: { value: 5, status: "explicit" },
      pace: { value: "balanced", status: "explicit" },
      crowd_tolerance: { value: 5, status: "explicit" },
      luxury_authenticity_dial: { value: 5, status: "explicit" },
      guided_independent: { value: 5, status: "explicit" },
      morning_night: { value: "Morning", status: "explicit" },
      shopping_interests: { value: "Textiles", status: "explicit" },
      photography_intent: { value: "Casual", status: "explicit" },
      ethical_prefs: { value: [], status: "explicit" },
      nightlife_style: { value: "Quiet", status: "explicit" },
      wellness: { value: "None", status: "explicit" },
    },
    accommodation: {
      property_character: { value: ["haveli", "palace"], status: "explicit" },
      star_band: { value: "4-star", status: "explicit" },
      must_have_amenities: { value: ["pool"], status: "explicit" },
      location_pref: { value: "Old city", status: "explicit" },
      one_splurge_night: { value: true, status: "explicit" },
      desert_camp_pref: { value: "Luxury", status: "explicit" },
    },
    transport: {
      intercity_mode: { value: ["private_car", "train"], status: "explicit" },
      max_drive_hours_per_day: { value: 5, status: "explicit" },
      road_trip_appetite: { value: "Stops", status: "explicit" },
      intracity_pref: { value: "Auto", status: "explicit" },
      arrival_departure_buffers: { value: "Relaxed", status: "explicit" },
    },
    contextual: {
      season_weather: { value: "Cool", status: "explicit" },
      festival_calendar: { value: [], status: "explicit" },
      monument_data: { value: "Open", status: "explicit" },
      wildlife_windows: { value: "Open", status: "explicit" },
      local_realities: { value: "Normal", status: "explicit" },
    },
    schema_version: "1"
  };

  const plan: PlanDocument = {
    plan_version: 1,
    at_a_glance: {
      route_map_url: null,
      city_sequence: [],
      nights_per_city: [],
      trip_theme: null,
      total_budget_estimate: null,
      best_single_decision: null,
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    },
    reasoning: {
      city_sequence_rationale: null,
      rejected_options: [],
      date_timing_rationale: null,
      budget_pace_tradeoffs: null,
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    },
    days: [],
    stays: [],
    logistics: {
      legs: [],
      booking_checklist: [],
      car_with_driver_guidance: null,
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    },
    ledger: {
      categories: [],
      total_estimated: 0,
      cash_vs_card_guidance: null,
      levers_to_cut_or_upgrade: [],
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    },
    practical: {
      packing_list: [],
      weather_outlook: null,
      sim_atms_tipping: null,
      cultural_etiquette: null,
      scam_warnings: [],
      safety_notes: null,
      emergency_contacts: [],
      visa_steps: null,
      key_phrases: [],
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    },
    contingencies: {
      rain_day_alternates: [],
      delay_fallbacks: [],
      sick_day_slack: null,
      rationale: null,
      links: [],
      confidence: null,
      verification: null,
      kb_ids: []
    }
  };

  return (
    <div className="min-h-screen bg-stone-50 p-8">
      <h1 className="text-2xl font-serif text-indigo-900 mb-4">AI-Powered Multi-Agent Travel Planner for Rajasthan</h1>
      <p className="text-stone-700">Frontend scaffolding initialized. Types loaded successfully.</p>
    </div>
  );
}
