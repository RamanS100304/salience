import { cva, type VariantProps } from 'class-variance-authority';
import * as React from 'react';

import { cn } from '@/lib/utils';

const badgeVariants = cva(
  'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium transition-colors',
  {
    variants: {
      variant: {
        default: 'bg-primary/15 text-primary border-transparent',
        secondary: 'bg-secondary text-secondary-foreground border-transparent',
        outline: 'border-border text-muted-foreground',
        success: 'bg-risk-low/15 text-risk-low border-transparent',
        warning: 'bg-risk-medium/15 text-risk-medium border-transparent',
        danger: 'bg-risk-high/15 text-risk-high border-transparent',
      },
    },
    defaultVariants: { variant: 'default' },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
