import kvSchoolRaw from './kv_school_campus.json';
import odishaFloodRaw from './odisha_flood_ward.json';
import crowdHallRaw from './crowd_hall.json';
import phcClinicRaw from './phc_clinic_fire_test.json';
import hostelCorridorRaw from './hostel_corridor_fire_test.json';
import coastalBazaarRaw from './coastal_bazaar_flood_test.json';
import { ScenarioDefinition } from '../engine/types.ts';
import { validateScenario } from './schema.ts';

export const BUNDLED_SCENARIOS: ScenarioDefinition[] = [
  validateScenario(kvSchoolRaw),
  validateScenario(odishaFloodRaw),
  validateScenario(crowdHallRaw),
];

export const UNSEEN_TEST_SCENARIOS: ScenarioDefinition[] = [
  validateScenario(phcClinicRaw),
  validateScenario(hostelCorridorRaw),
  validateScenario(coastalBazaarRaw),
];

export function getScenarioById(id: string): ScenarioDefinition {
  return (
    BUNDLED_SCENARIOS.find((s) => s.id === id) ??
    UNSEEN_TEST_SCENARIOS.find((s) => s.id === id) ??
    BUNDLED_SCENARIOS[0]
  );
}
