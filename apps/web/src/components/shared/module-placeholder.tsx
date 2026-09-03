import { ArrowLeft, Check, type LucideIcon } from 'lucide-react';
import Link from 'next/link';

import { PageHeader } from '@/components/shared/page-header';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';

/**
 * A destination that exists in the navigation but not yet in the product.
 *
 * Salience is built module by module against an approved roadmap, so during
 * Semester 1 there are always routes that are real, protected, and navigable
 * while their contents are still scheduled. This is what those routes render.
 *
 * It is a designed state, not a stub. It names the module that fills the page
 * in and lists exactly what will land here, which makes the sidebar an accurate
 * map of the whole system rather than a partial one — and makes the difference
 * between "not built yet" and "broken" unmistakable to anyone demonstrating it.
 */
interface ModulePlaceholderProps {
  title: string;
  /** The roadmap module that delivers this page, e.g. "Module 3". */
  module: string;
  description: string;
  icon: LucideIcon;
  /** What this page will contain once the module lands. */
  delivers: readonly string[];
}

export function ModulePlaceholder({
  title,
  module,
  description,
  icon: Icon,
  delivers,
}: ModulePlaceholderProps) {
  return (
    <div className="space-y-8">
      <PageHeader
        title={title}
        description={description}
        eyebrow={
          <Badge variant="outline" className="gap-1.5">
            <Icon className="size-3" aria-hidden />
            Scheduled for {module}
          </Badge>
        }
        actions={
          <Button asChild variant="outline">
            <Link href="/dashboard">
              <ArrowLeft aria-hidden />
              Dashboard
            </Link>
          </Button>
        }
      />

      <Card className="border-dashed">
        <CardContent className="p-6">
          <p className="text-sm font-medium">What lands here</p>
          <ul className="mt-4 space-y-2.5">
            {delivers.map((item) => (
              <li key={item} className="flex items-start gap-3">
                <span className="border-border bg-surface mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md border">
                  <Check className="text-muted-foreground size-3" aria-hidden />
                </span>
                <span className="text-muted-foreground text-sm leading-relaxed">{item}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  );
}
