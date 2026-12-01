export interface Patient {
  id: string;
  label: string;
  synthetic: boolean;
  age: number;
  sex: string | null;
  user_id: string | null;
}
export interface User {
  id: string;
  email: string;
  role: string;
}
export interface Row {
  id: string;
  created_at: string;
  [key: string]: unknown;
}
export interface Session {
  user: User;
  patients: Patient[];
}
export interface Observation extends Row {
  code: string;
  value: number;
  unit: string;
  measured_at: string;
  quality: string;
  source: string;
}
export interface Food extends Row {
  name: string;
  allergen_reviewed: boolean;
}
export interface Meal {
  id: string;
  at: string;
  group: string;
  source: string;
  preparation: string;
  items: { food_id: string; name: string; grams: number }[];
  nutrients: Record<string, { value: number | null; unit: string }>;
  response: {
    status: string;
    iauc?: number;
    baseline?: number;
    peak_mmol_l?: number;
    time_to_peak_minutes?: number;
    coverage?: number;
  };
  glucose: [string, number][];
}
export interface MealProfile {
  items: Meal[];
  groups: Record<
    string,
    {
      repeat_count: number;
      mean_iauc: number;
      sd_iauc: number | null;
      unit: string;
    }
  >;
}
export interface Episode extends Row {
  state: string;
  version: number;
  goal: string;
  review_at: string;
  requirements: Record<string, string>;
  challenges: Record<string, unknown>[];
}
export interface Diary extends Row {
  kind: string;
  measured_at: string;
  details: Record<string, unknown>;
  status: string;
}
export interface Plan extends Row {
  status: string;
  strategy: string;
  content: Record<string, unknown>;
  version: number;
}
export interface Entitlement extends Row {
  source: string;
  status: string;
  ends_at: string;
  checkout_id: string | null;
  coverage: string[];
}
export interface Access {
  premium: boolean;
  items: Entitlement[];
}
export interface Offer extends Row {
  key: string;
  name: string;
  kind: string;
  price_centimes: number;
  requires_authorization: boolean;
}
export interface Order extends Row {
  offer_id: string;
  state: string;
  checkout_id: string | null;
}
export interface Workspace {
  safety_review_required?: boolean;
  safety_review_queue?: Row[];
  patient: Patient;
  onboarding: Record<string, unknown> | null;
  baseline: Record<string, unknown>;
  timeline: { items: { at: string; type: string; record: Row }[] };
  plans: { items: Plan[] };
  treatments: Row[];
  neurophysiology: Row[];
  health_model: { hypotheses: Row[] };
}
export interface Data {
  episodes: Episode[];
  diary: Diary[];
  consents: Row[];
  access: Access;
  orders: Order[];
  workspace: Workspace | null;
  meals: MealProfile;
  labs: Observation[];
  medications: Row[];
  assessments: Row[];
  progress: Record<string, Observation[]>;
}
