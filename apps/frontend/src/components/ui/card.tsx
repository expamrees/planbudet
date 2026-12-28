import * as React from "react";
import { cn } from "@/lib/utils";
function Card({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card" className={cn("rounded-2xl border border-neutral-200 bg-white p-6 shadow-sm", className)} {...props} />;
}
export { Card };
