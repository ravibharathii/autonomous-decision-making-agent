import type { Metadata } from "next";
import type { ReactNode } from "react";

import "./styles.css";


export const metadata: Metadata = {
  title: "Personalized Study Planner",
  description: "Create a prerequisite-aware study plan for AWS Bedrock AgentCore."
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
