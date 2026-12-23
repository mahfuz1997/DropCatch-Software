import { useState } from "react";
import { useData } from "@/lib/api";
import { CheckMark, Field, Textarea } from "./controls";

/** Topics and words the app may never buy by itself. */
export function AvoidFields({ d, set }: { d: any; set: (p: any) => void }) {
  const { data } = useData("/api/avoid"), [text, setText] = useState<string>((d?.words ?? []).join(", "));
  const has = (k: string) => d.topics.includes(k);
  return (
    <div className="space-y-5">
      <div className="grid gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
        {(data?.all ?? []).map((t: any) => <label key={t.key} className="flex cursor-pointer items-start gap-3"><span className="mt-0.5"><CheckMark label={t.label} checked={has(t.key)} onChange={(on) => set({ topics: on ? [...d.topics, t.key] : d.topics.filter((k: string) => k !== t.key) })} /></span>
          <span><span className="block font-medium">{t.label}</span><span className="text-ink-3">{t.covers}</span></span></label>)}
      </div>
      <Field label="Your own words" hint="Separated by commas. A name that contains one, even inside a longer word, is never bought by itself."><Textarea value={text} placeholder="crypto, trump, tiktok" className="min-h-20" onChange={(e) => { setText(e.target.value); set({ words: e.target.value.split(/[\s,;]+/).filter(Boolean) }); }} /></Field>
    </div>
  );
}
