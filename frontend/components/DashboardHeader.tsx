"use client";

import { Clock, Zap } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { formatTimestamp } from "@/lib/dates";
import { useDashboard } from "./DashboardProvider";

const TABS = [
  { href: "/", label: "Resumen del sistema" },
  { href: "/hydro", label: "Aportes y embalses" },
];

export function DashboardHeader() {
  const pathname = usePathname();
  const { updatedAt, isLoading } = useDashboard();
  return (
    <header className="header">
      <span className="brand"><Zap aria-hidden size={25} fill="currentColor" /> Sistema Energético Colombiano</span>
      <nav aria-label="Tableros">
        {TABS.map((tab) => (
          <Link key={tab.href} href={tab.href} aria-current={pathname === tab.href ? "page" : undefined}>{tab.label}</Link>
        ))}
      </nav>
      <p className="updated">
        <Clock aria-hidden size={15} />
        {updatedAt ? `Última actualización: ${formatTimestamp(updatedAt)}` : isLoading ? "Consultando…" : "Actualización no disponible"}
      </p>
    </header>
  );
}
