'use client';

import { Moon, Sun } from 'lucide-react';
import { useTheme } from 'next-themes';

import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { useMounted } from '@/hooks/use-mounted';

/**
 * Dark ⇄ light.
 *
 * Dark is the product's default (ADR-011) and the theme the palette was
 * designed in; light exists because analysts print, share screenshots, and work
 * next to windows.
 *
 * The icon is only correct once the resolved theme is known, and the server
 * cannot know it, so until hydration the button renders at its final size with
 * no glyph. That reserves the space without asserting a state — swapping the
 * icon after hydration would be a visible flicker on every page load.
 */
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const mounted = useMounted();
  const isDark = resolvedTheme !== 'light';

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="text-muted-foreground hover:text-foreground size-9"
          onClick={() => setTheme(isDark ? 'light' : 'dark')}
          aria-label={
            mounted ? (isDark ? 'Switch to light theme' : 'Switch to dark theme') : 'Switch theme'
          }
        >
          {mounted ? isDark ? <Moon aria-hidden /> : <Sun aria-hidden /> : null}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{isDark ? 'Light theme' : 'Dark theme'}</TooltipContent>
    </Tooltip>
  );
}
