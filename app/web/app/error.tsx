"use client";

import { ErrorMessage } from "./ui";

export default function PageError({ reset }: { reset: () => void }) {
  return (
    <main>
      <title>Problem - Sensor console</title>
      <h1>This page has a problem</h1>
      <ErrorMessage>The console could not show this page.</ErrorMessage>
      <button onClick={reset}>Try again</button>
    </main>
  );
}
