"use client";

import { useEffect, useRef } from "react";
import { useFormStatus } from "react-dom";
import { saveAgePreference } from "../app/age-action";

function AgeButtons() {
  const { pending } = useFormStatus();
  return <>
    <button name="age" value="under18" disabled={pending}>Нет, мне нет 18</button>
    <button name="age" value="adult" disabled={pending}>Да, мне есть 18</button>
  </>;
}

export function AgeGate() {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal();
  }, []);
  return <dialog className="age-gate" ref={dialog} aria-labelledby="age-gate-title" aria-describedby="age-gate-description"
    onCancel={event => event.preventDefault()}>
    <h2 id="age-gate-title">Вам уже исполнилось 18 лет?</h2>
    <p id="age-gate-description">От ответа зависит, какие площадки и события появятся в афише.</p>
    <form action={saveAgePreference}><AgeButtons /></form>
  </dialog>;
}
