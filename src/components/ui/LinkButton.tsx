"use client";

import { cn } from "@/lib/utils";
import Link from "next/link";
import { ReactNode } from "react";

interface LinkButtonProps {
  href: string;
  variant?: "primary" | "secondary" | "outline" | "ghost";
  size?: "sm" | "md" | "lg";
  glow?: boolean;
  className?: string;
  children: ReactNode;
}

export function LinkButton({
  href,
  variant = "primary",
  size = "md",
  glow = false,
  className,
  children,
}: LinkButtonProps) {
  const baseStyles =
    "inline-flex items-center justify-center font-medium rounded-lg transition-all duration-300";

  const variants = {
    primary: "bg-cyan text-background hover:bg-cyan/90 active:scale-[0.98]",
    secondary: "bg-navy text-white hover:bg-navy/90 active:scale-[0.98]",
    outline: "border-2 border-cyan text-cyan hover:bg-cyan/10 active:scale-[0.98]",
    ghost: "text-foreground hover:bg-surface-light active:scale-[0.98]",
  };

  const sizes = {
    sm: "px-4 py-2 text-sm",
    md: "px-6 py-3 text-base",
    lg: "px-8 py-4 text-lg",
  };

  return (
    <Link
      href={href}
      className={cn(
        baseStyles,
        variants[variant],
        sizes[size],
        glow && "glow-sm hover:glow",
        className
      )}
    >
      {children}
    </Link>
  );
}
