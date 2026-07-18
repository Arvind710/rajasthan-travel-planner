import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export interface SectionSkeletonProps {
  variant?: "day-card" | "stay-card" | "ledger" | "line";
  className?: string;
}

/** Magazine-feel loading blocks for the streaming plan theatre. */
export function SectionSkeleton({ variant = "line", className }: SectionSkeletonProps) {
  if (variant === "day-card") {
    return (
      <div className={cn("rounded-[var(--radius-hero)] border border-border-subtle bg-surface-raised p-6", className)}>
        <Skeleton className="h-4 w-16" />
        <Skeleton className="mt-2 h-7 w-full max-w-56" />
        <div className="mt-6 flex flex-col gap-4">
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex gap-4">
              <Skeleton className="h-16 w-16 flex-none" />
              <div className="flex-1 space-y-2">
                <Skeleton className="h-4 w-2/3" />
                <Skeleton className="h-3 w-1/3" />
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (variant === "stay-card") {
    return (
      <div className={cn("flex gap-4", className)}>
        <Skeleton className="aspect-[4/5] w-40 flex-none" />
        <div className="min-w-0 flex-1 space-y-2 pt-1">
          <Skeleton className="h-3 w-20" />
          <Skeleton className="h-6 w-full max-w-48" />
          <Skeleton className="h-4 w-full max-w-32" />
          <Skeleton className="h-4 w-full" />
        </div>
      </div>
    );
  }

  if (variant === "ledger") {
    return (
      <div className={cn("space-y-2 rounded-[var(--radius-card)] border border-border-subtle p-4", className)}>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="flex justify-between">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-16" />
          </div>
        ))}
      </div>
    );
  }

  return <Skeleton className={cn("h-4 w-full", className)} />;
}
