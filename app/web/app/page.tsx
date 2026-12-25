"use client";

import { useEffect, useState } from "react";

const HEADINGS = {
  checking: "Checking the API",
  healthy: "API is healthy",
  unhealthy: "API is unhealthy",
};

export default function Page() {
  const [health, setHealth] = useState<keyof typeof HEADINGS>("checking");

  useEffect(() => {
    fetch("/api/health", { cache: "no-store" })
      .then(async (response) => {
        const body = await response.json();
        const ok = response.ok && body.status === "ok";
        setHealth(ok ? "healthy" : "unhealthy");
      })
      .catch(() => setHealth("unhealthy"));
  }, []);

  return (
    <main>
      <h1>{HEADINGS[health]}</h1>
    </main>
  );
}
