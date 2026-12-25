import { type FormEvent, useEffect, useRef, useState } from "react";
import * as api from "./api";
import { ProfileFields } from "./ProfileFields";

interface Props {
  profile: api.Profile;
  onClose: () => void;
  onSaved: (profile: api.Profile) => void;
}

export function ProfileDialog({ profile, onClose, onSaved }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const { diet, allergens, city, address, budget } = profile;
  const [value, setValue] = useState<api.ProfileInput>({ diet, allergens, city, address, budget });
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      onSaved(await api.saveProfile(value));
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  async function copyToken() {
    await navigator.clipboard.writeText(api.getToken() ?? "");
    setCopied(true);
  }

  return (
    <dialog ref={dialog} onClose={onClose} aria-labelledby="profile-title">
      <form onSubmit={save}>
        <h2 id="profile-title">Your profile</h2>
        <ProfileFields value={value} onChange={setValue} />
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions">
          <button className="button">Save</button>
          <button type="button" className="button secondary" onClick={() => dialog.current?.close()}>Cancel</button>
        </div>
      </form>
      <section className="connect">
        <h2>Use Twiggy from another assistant</h2>
        <p className="hint">Add this MCP server and send your token as a bearer token. Keep the token private.</p>
        <code>{location.origin}/mcp</code>
        <button type="button" className="button secondary" onClick={copyToken}>{copied ? "Copied" : "Copy token"}</button>
      </section>
    </dialog>
  );
}
