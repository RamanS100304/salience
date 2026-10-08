'use client';

import { createContext, useCallback, useContext, useLayoutEffect, useState } from 'react';

/**
 * Names for the identifiers in the address, so the trail reads
 * "People › Demo B › Conversations › Escalation" rather than two hashes.
 *
 * The trail is derived from the pathname in the shell (M2), which cannot know
 * what an id is called; the page that fetched the person or the conversation
 * does. A page states the name with `<CrumbName>` and the shell reads it here.
 *
 * Deliberately not the Zustand store: that holds interface state only
 * (frontend invariant 2), and a name is the server's data. This is a mirror of
 * what the page already rendered, owned by the page — it is registered while
 * the page is mounted and removed when it unmounts, so a name never outlives
 * the page that knew it. Until a page registers one (the first paint of a hard
 * load, or an error page) the trail falls back to the shortened id, as before.
 *
 * Why it mattered: ids are UUIDv7, which begin with their creation time, so a
 * person and a conversation created in the same second showed the same
 * `#01a116bd` twice in one trail (found in the M6 review).
 */

type Register = (id: string, label: string) => () => void;

const NamesContext = createContext<ReadonlyMap<string, string>>(new Map());
const RegisterContext = createContext<Register | null>(null);

export function CrumbNamesProvider({ children }: { children: React.ReactNode }) {
  const [names, setNames] = useState<ReadonlyMap<string, string>>(() => new Map());

  const register = useCallback<Register>((id, label) => {
    setNames((current) => {
      if (current.get(id) === label) return current;
      const next = new Map(current);
      next.set(id, label);
      return next;
    });
    return () =>
      setNames((current) => {
        if (current.get(id) !== label) return current;
        const next = new Map(current);
        next.delete(id);
        return next;
      });
  }, []);

  return (
    <RegisterContext.Provider value={register}>
      <NamesContext.Provider value={names}>{children}</NamesContext.Provider>
    </RegisterContext.Provider>
  );
}

/** The names registered by the current page, keyed by id. */
export function useCrumbNames(): ReadonlyMap<string, string> {
  return useContext(NamesContext);
}

/**
 * Name an id in the trail for as long as this page is shown. Renders nothing.
 *
 * A layout effect, so on a client navigation the trail is named in the same
 * frame as the page appears rather than flashing the id first.
 */
export function CrumbName({ id, label }: { id: string; label: string }) {
  const register = useContext(RegisterContext);
  useLayoutEffect(() => register?.(id, label), [register, id, label]);
  return null;
}

/** Several at once, for a page that knows both the person and the conversation. */
export function CrumbNames({ names }: { names: Readonly<Record<string, string>> }) {
  return (
    <>
      {Object.entries(names).map(([id, label]) => (
        <CrumbName key={id} id={id} label={label} />
      ))}
    </>
  );
}
