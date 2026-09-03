'use client';

import { Plus, X } from 'lucide-react';
import type { FieldErrors, UseFieldArrayReturn, UseFormRegister } from 'react-hook-form';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';

import type { PersonFormValues } from '../schemas';

/**
 * The key–value editor for a subject's research attributes.
 *
 * Split out of the form because it is the only part of it with structure: a
 * `useFieldArray` with its own add and remove affordances, its own per-row
 * errors, and its own empty state. Leaving it inline made the form component
 * twice as long and hid the four fields that actually matter.
 *
 * The heading is a `<legend>` inside a `<fieldset>`, not a styled `<p>`. A
 * screen reader announces the group name before each row, which is the
 * difference between hearing "attribute name, edit text" five times and knowing
 * which group you are in.
 */
interface AttributesEditorProps {
  fieldArray: UseFieldArrayReturn<PersonFormValues, 'attributes'>;
  register: UseFormRegister<PersonFormValues>;
  errors: FieldErrors<PersonFormValues>;
  disabled?: boolean;
}

export function AttributesEditor({
  fieldArray,
  register,
  errors,
  disabled,
}: AttributesEditorProps) {
  const { fields, append, remove } = fieldArray;
  const rowErrors = errors.attributes;

  return (
    <fieldset className="space-y-3" disabled={disabled}>
      <div className="flex items-center justify-between gap-3">
        <div className="space-y-1">
          <legend className="text-sm font-medium">Attributes</legend>
          <p className="text-muted-foreground text-xs">
            Cohort, study arm, or any other research context. Never identifying information.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          onClick={() => append({ key: '', value: '' })}
        >
          <Plus aria-hidden />
          Add
        </Button>
      </div>

      {fields.length === 0 ? (
        <p className="border-border text-muted-foreground rounded-lg border border-dashed px-3 py-4 text-center text-xs">
          No attributes recorded.
        </p>
      ) : (
        <ul className="space-y-2">
          {fields.map((field, index) => {
            const keyError = Array.isArray(rowErrors) ? rowErrors[index]?.key?.message : undefined;
            const valueError = Array.isArray(rowErrors)
              ? rowErrors[index]?.value?.message
              : undefined;

            return (
              <li key={field.id} className="space-y-1.5">
                <div className="flex items-start gap-2">
                  <div className="flex-1">
                    <Label className="sr-only" htmlFor={`attributes.${index}.key`}>
                      Attribute name
                    </Label>
                    <Input
                      id={`attributes.${index}.key`}
                      placeholder="cohort"
                      aria-invalid={keyError ? true : undefined}
                      {...register(`attributes.${index}.key`)}
                    />
                  </div>
                  <div className="flex-1">
                    <Label className="sr-only" htmlFor={`attributes.${index}.value`}>
                      Attribute value
                    </Label>
                    <Input
                      id={`attributes.${index}.value`}
                      placeholder="control"
                      aria-invalid={valueError ? true : undefined}
                      {...register(`attributes.${index}.value`)}
                    />
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    onClick={() => remove(index)}
                    aria-label={`Remove attribute ${index + 1}`}
                  >
                    <X aria-hidden />
                  </Button>
                </div>

                {keyError || valueError ? (
                  <p className="text-destructive text-xs">{keyError ?? valueError}</p>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </fieldset>
  );
}
