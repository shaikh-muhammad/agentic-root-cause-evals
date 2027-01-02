import type { Page } from "@playwright/test";

/** For example "button Play". Count is how many on the page have this kind and name. */
export type Found = { element: string; count: number };

/**
 * Every control that the page shows now, found without a list of them: whatever takes the
 * focus when it is given, whatever is a control by its tag or role, also when it is turned
 * off, and whatever has its own code for a click or a key.
 */
export async function findControls(page: Page): Promise<Found[]> {
  const names = await page.evaluate(() => {
    const CONTROL =
      "a[href], area[href], button, input:not([type=hidden]), select, textarea, summary, " +
      "iframe, object, embed, audio[controls], video[controls], [tabindex], " +
      "[contenteditable]:not([contenteditable=false]), [role=button], [role=link], " +
      "[role=checkbox], [role=radio], [role=switch], [role=tab], [role=menuitem], " +
      "[role=option], [role=combobox], [role=textbox], [role=slider], [role=spinbutton]";
    const HANDLER = /^on(Click|DoubleClick|ContextMenu|Mouse|Pointer|Touch|Key|Drag|Drop)/;
    const FIELDS = ["text", "password", "email", "number", "search", "tel", "url", "textarea"];

    function* everything(root: Document | ShadowRoot): Generator<Element> {
      for (const element of root.querySelectorAll("*")) {
        yield element;
        if (element.shadowRoot) yield* everything(element.shadowRoot);
      }
    }
    function takesFocus(element: Element) {
      if (!(element instanceof HTMLElement || element instanceof SVGElement)) return false;
      element.focus({ preventScroll: true });
      const root = element.getRootNode() as Document | ShadowRoot;
      const took = root.activeElement === element;
      if (took) element.blur();
      return took;
    }
    function hasHandler(element: Element) {
      // React keeps the handlers of an element in a property with a random end.
      const key = Object.keys(element).find((name) => name.startsWith("__reactProps$"));
      const props = key ? (element as any)[key] : {};
      const byReact = Object.keys(props).some((name) => HANDLER.test(name) && props[name]);
      return byReact || (element as any).onclick !== null && "onclick" in element;
    }
    function kind(element: Element) {
      const role = element.getAttribute("role");
      if (role) return role;
      const tag = element.tagName.toLowerCase();
      if (tag === "a") return "link";
      const type = (element as HTMLInputElement).type;
      if (tag === "input" && ["submit", "reset", "image"].includes(type)) return "button";
      if (tag === "input" || tag === "textarea") return FIELDS.includes(type) ? "field" : type;
      return tag;
    }
    function name(element: Element) {
      const label = (element as HTMLInputElement).labels?.[0];
      const text = element.getAttribute("aria-label") ?? label?.textContent ?? element.textContent;
      return (text ?? "").replace(/\s+/g, " ").trim() || "without a name";
    }

    return [...everything(document)]
      .filter((element) => element !== document.body && element !== document.documentElement)
      .filter((element) => element.checkVisibility({ visibilityProperty: true }))
      .filter((e) => e.matches(CONTROL) || hasHandler(e) || takesFocus(e))
      .map((element) => `${kind(element)} ${name(element)}`);
  });
  const counts = new Map<string, number>();
  for (const name of names) {
    const element = name.replace(/^link Case \d+$/, "link Case N");
    counts.set(element, (counts.get(element) ?? 0) + 1);
  }
  return [...counts].map(([element, count]) => ({ element, count }));
}
