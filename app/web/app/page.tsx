"use client";

import { useRouter } from "next/navigation";
import { type SubmitEvent, useEffect, useState } from "react";

import { call, saveUser, type User } from "./api";
import { ErrorMessage } from "./ui";

export default function SignInPage() {
  const router = useRouter();
  // Not before the browser runs this code, or the form would send itself.
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (window.location.search === "?ended") {
      setError("Your session has ended. Sign in again.");
    }
    setReady(true);
  }, []);

  async function signIn(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setReady(false);
    setError("");
    try {
      saveUser(await call<User>("/login", Object.fromEntries(form)));
      router.push("/sensors");
    } catch (error) {
      setError((error as Error).message);
      setReady(true);
    }
  }

  return (
    <main className="sign-in">
      <title>Sign in - Sensor console</title>
      <h1>Sensor console: sign in</h1>
      <ErrorMessage>{error}</ErrorMessage>
      <form method="post" onSubmit={signIn}>
        <label>
          Username
          <input name="username" autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
          />
        </label>
        <button disabled={!ready}>Sign in</button>
      </form>
      <h2>Demo users</h2>
      <table>
        <thead>
          <tr>
            <th>Username</th>
            <th>Password</th>
            <th>Can do</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>engineer</td>
            <td>engineer-demo</td>
            <td>Read, open cases and approve repairs</td>
          </tr>
          <tr>
            <td>viewer</td>
            <td>viewer-demo</td>
            <td>Read only</td>
          </tr>
        </tbody>
      </table>
    </main>
  );
}
