/**
 * Static [lon, lat] lookup for Rajasthan cities/districts used by RouteMap
 * pin placement. Public geographic coordinates, not KB business data — the
 * PlanDocument contract only carries city *names* (TripAtAGlance.city_sequence),
 * never coordinates, so pin placement is a presentation-only concern here.
 */
export const RAJASTHAN_CITY_COORDS: Record<string, [number, number]> = {
  jaipur: [75.7873, 26.9124],
  udaipur: [73.7125, 24.5854],
  jodhpur: [73.0243, 26.2389],
  jaisalmer: [70.9083, 26.9157],
  pushkar: [74.5511, 26.4899],
  ajmer: [74.6399, 26.4499],
  bikaner: [73.3119, 28.0229],
  mount_abu: [72.7156, 24.5926],
  "mount abu": [72.7156, 24.5926],
  chittorgarh: [74.6269, 24.8887],
  ranthambore: [76.3897, 26.0173],
  bundi: [75.6499, 25.4305],
  kota: [75.8648, 25.2138],
  alwar: [76.6346, 27.5665],
  bharatpur: [77.4895, 27.2152],
  shekhawati: [75.35, 27.85],
  nagaur: [73.7332, 27.2],
  jhalawar: [76.1611, 24.5981],
  sawai_madhopur: [76.3529, 26.0173],
  "sawai madhopur": [76.3529, 26.0173],
  agra: [78.0081, 27.1767],
  delhi: [77.209, 28.6139],
};

export function lookupCityCoords(name: string): [number, number] | null {
  const key = name.trim().toLowerCase().replace(/\s+/g, "_");
  return RAJASTHAN_CITY_COORDS[key] ?? RAJASTHAN_CITY_COORDS[name.trim().toLowerCase()] ?? null;
}
