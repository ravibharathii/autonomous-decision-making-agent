import { expect, it } from "vitest";

import RootLayout from "@/app/layout";


it("renders application children inside the document shell", () => {
  const content = <main>Planner content</main>;
  const layout = RootLayout({ children: content });

  expect(layout.type).toBe("html");
  expect(layout.props.lang).toBe("en");
  expect(layout.props.children.props.children).toBe(content);
});
