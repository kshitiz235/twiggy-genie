import type { Diet, ProfileInput } from "./api";

const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const DIETS: [Diet, string][] = [
  ["veg", "Vegetarian"], ["jain", "Jain"], ["eggetarian", "Eggetarian"], ["nonveg", "Non-vegetarian"],
];
const ALLERGENS: [string, string][] = [
  ["dairy", "Dairy"], ["egg", "Egg"], ["gluten", "Gluten"], ["peanut", "Peanut"],
  ["shellfish", "Shellfish"], ["soy", "Soy"], ["tree_nut", "Tree nuts"],
];

export const EMPTY_PROFILE: ProfileInput = {
  diet: "veg", allergens: [], city: "Bengaluru", address: "", budget: null,
};

interface Props {
  value: ProfileInput;
  onChange: (value: ProfileInput) => void;
}

export function ProfileFields({ value, onChange }: Props) {
  const set = (changes: Partial<ProfileInput>) => onChange({ ...value, ...changes });
  const toggle = (allergen: string) =>
    set({
      allergens: value.allergens.includes(allergen)
        ? value.allergens.filter((a) => a !== allergen)
        : [...value.allergens, allergen],
    });
  // Keep allergies we have no box for, so saving never drops one silently.
  const others = value.allergens.filter((a) => !ALLERGENS.some(([id]) => id === a));

  return (
    <>
      <div className="field-row">
        <label className="field">
          Diet
          <select value={value.diet} onChange={(e) => set({ diet: e.target.value as Diet })}>
            {DIETS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <label className="field">
          City
          <select value={value.city} onChange={(e) => set({ city: e.target.value, address: "" })}>
            {CITIES.map((city) => <option key={city}>{city}</option>)}
          </select>
        </label>
      </div>
      <fieldset className="field">
        <legend>Allergies</legend>
        <div className="chips">
          {[...ALLERGENS, ...others.map((a): [string, string] => [a, a])].map(([id, name]) => (
            <label key={id} className="chip">
              <input type="checkbox" checked={value.allergens.includes(id)} onChange={() => toggle(id)} />
              {name}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="field">
        Delivery address
        <input
          value={value.address} maxLength={200} autoComplete="street-address"
          placeholder={`${value.city} city centre`}
          onChange={(e) => set({ address: e.target.value })}
        />
      </label>
      <label className="field">
        Budget per order, in rupees (optional)
        <input
          type="number" min={1} max={1000000} inputMode="numeric" value={value.budget ?? ""}
          onChange={(e) => set({ budget: e.target.value ? Number(e.target.value) : null })}
        />
      </label>
    </>
  );
}
