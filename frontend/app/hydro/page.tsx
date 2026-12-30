import type { Metadata } from "next";
import { HydrologyBoard } from "@/components/HydrologyBoard";

export const metadata: Metadata = { title: "Aportes y embalses" };

export default function Page() {
  return <HydrologyBoard />;
}
