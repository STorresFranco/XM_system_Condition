import type { Metadata } from "next";
import { Suspense, type ReactNode } from "react";
import { DashboardHeader } from "@/components/DashboardHeader";
import { DashboardProvider } from "@/components/DashboardProvider";
import { GlobalFilters } from "@/components/GlobalFilters";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Resumen del sistema · Sistema Eléctrico", template: "%s · Sistema Eléctrico" },
  description: "Demanda, aportes, embalses, precio de bolsa y generación del sistema eléctrico colombiano.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es-CO">
      <body>
        <Suspense>
          <DashboardProvider>
            <DashboardHeader />
            <main>
              <GlobalFilters />
              {children}
            </main>
          </DashboardProvider>
        </Suspense>
      </body>
    </html>
  );
}
