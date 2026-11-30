"use client";
import { useEffect, useState } from "react";
import { Button, Card, ErrorNote, Field } from "@/components/ui";
import { patch, post } from "@/lib/api";
import { useInvalidate, useMe, useMutation } from "@/lib/hooks";
import { useUI } from "@/lib/store";

export default function Settings() {
  const { data: me } = useMe();
  const inv = useInvalidate();
  const ui = useUI();
  const [profile, setProfile] = useState({ display_name: "", country: "IN", timezone: "Asia/Kolkata", bio: "" });
  const [prefs, setPrefs] = useState({ default_exchange: "NSE", email_notifications: true });
  const [pw, setPw] = useState("");
  useEffect(() => {
    if (!me) return;
    setProfile({ display_name: me.profile?.display_name ?? "", country: me.profile?.country ?? "IN", timezone: me.profile?.timezone ?? "Asia/Kolkata", bio: me.profile?.bio ?? "" });
    setPrefs({ default_exchange: me.preferences?.default_exchange ?? "NSE", email_notifications: me.preferences?.email_notifications ?? true });
  }, [me]);
  const saveProfile = useMutation({ mutationFn: () => patch("/auth/me/profile", profile), onSuccess: () => inv("me") });
  const savePrefs = useMutation({ mutationFn: () => patch("/auth/me/preferences", { ...prefs, theme: ui.theme, reduced_motion: ui.reducedMotion }), onSuccess: () => inv("me") });
  const changePw = useMutation({ mutationFn: () => post("/auth/password-update", { password: pw }), onSuccess: () => setPw("") });
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <h1 className="text-2xl font-bold tracking-tight">Settings</h1>
      <Card title="Profile" subtitle={me?.email}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Display name"><input className="input" maxLength={80} value={profile.display_name} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} /></Field>
          <Field label="Country (ISO code)"><input className="input uppercase" maxLength={2} value={profile.country} onChange={(e) => setProfile({ ...profile, country: e.target.value.toUpperCase() })} /></Field>
          <Field label="Time zone"><input className="input" value={profile.timezone} onChange={(e) => setProfile({ ...profile, timezone: e.target.value })} /></Field>
          <Field label="Bio"><input className="input" maxLength={500} value={profile.bio} onChange={(e) => setProfile({ ...profile, bio: e.target.value })} /></Field>
        </div>
        <ErrorNote error={saveProfile.error} />
        <Button className="mt-3" loading={saveProfile.isPending} onClick={() => saveProfile.mutate()}>{saveProfile.isSuccess ? "Saved" : "Save profile"}</Button>
      </Card>
      <Card title="Preferences">
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Theme"><select className="input" value={ui.theme} onChange={(e) => ui.setTheme(e.target.value as "dark" | "light")}><option value="dark">Dark</option><option value="light">Light</option></select></Field>
            <Field label="Default exchange"><select className="input" value={prefs.default_exchange} onChange={(e) => setPrefs({ ...prefs, default_exchange: e.target.value })}>{["NSE", "BSE", "NASDAQ", "NYSE"].map((x) => <option key={x}>{x}</option>)}</select></Field>
          </div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={ui.reducedMotion} onChange={(e) => ui.setReducedMotion(e.target.checked)} /> Reduce motion (also follows your OS setting)</label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={prefs.email_notifications} onChange={(e) => setPrefs({ ...prefs, email_notifications: e.target.checked })} /> Allow email notifications</label>
          <ErrorNote error={savePrefs.error} />
          <Button loading={savePrefs.isPending} onClick={() => savePrefs.mutate()}>{savePrefs.isSuccess ? "Saved" : "Save preferences"}</Button>
        </div>
      </Card>
      <Card title="Change password">
        <form onSubmit={(e) => { e.preventDefault(); changePw.mutate(); }} className="flex flex-wrap items-end gap-2">
          <div className="flex-1"><Field label="New password"><input className="input" type="password" autoComplete="new-password" minLength={8} required value={pw} onChange={(e) => setPw(e.target.value)} /></Field></div>
          <Button type="submit" loading={changePw.isPending}>{changePw.isSuccess ? "Updated" : "Update"}</Button>
        </form>
        <ErrorNote error={changePw.error} />
      </Card>
    </div>
  );
}
