'use client';

import { zodResolver } from '@hookform/resolvers/zod';
import { AlertTriangle, Loader2 } from 'lucide-react';
import * as React from 'react';
import { useFieldArray, useForm } from 'react-hook-form';

import { Field } from '@/components/shared/field';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { notify } from '@/lib/toast';
import type { Person } from '@/types/api';

import { createPersonAction, updatePersonAction } from '../actions';
import {
  AGE_BANDS,
  AGE_BAND_LABELS,
  MAX_PERSON_CODE_LENGTH,
  NONE_VALUE,
  type PersonFormValues,
  type PreservedAttributes,
  emptyPersonForm,
  fromPerson,
  personFormSchema,
} from '../schemas';
import { AttributesEditor } from './attributes-editor';

/**
 * Create and edit a subject.
 *
 * One dialog for both, because they are the same form: the fields, the
 * validation and the failure handling are identical, and the only differences
 * are the title, the verb on the button and whether an id is being updated.
 * Two components would be two places to fix the next validation rule.
 *
 * Validation is react-hook-form + Zod on the client, the same schema again
 * inside the Server Action, and Pydantic behind that. The first is for the
 * person typing; the last is the one that decides.
 *
 * `open` is controlled by the caller so the same dialog can be opened from a
 * page header, from a table row, and from an empty state's call to action.
 */
interface PersonFormDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Absent for a create. */
  person?: Person;
  /** Called after a successful save, with the row the API returned. */
  onSaved?: (person: Person) => void;
}

export function PersonFormDialog({ open, onOpenChange, person, onSaved }: PersonFormDialogProps) {
  const isEdit = person !== undefined;
  const [formError, setFormError] = React.useState<string | null>(null);

  // Recomputed whenever the subject changes, so opening the dialog on a
  // different row does not show the previous row's values for a frame.
  const initial = React.useMemo(
    () =>
      person
        ? fromPerson(person)
        : { values: emptyPersonForm, preservedAttributes: {} as PreservedAttributes },
    [person],
  );

  const form = useForm<PersonFormValues>({
    resolver: zodResolver(personFormSchema),
    defaultValues: initial.values,
  });
  const {
    register,
    handleSubmit,
    reset,
    setError,
    setValue,
    watch,
    formState: { errors, isSubmitting },
  } = form;

  const attributes = useFieldArray({ control: form.control, name: 'attributes' });

  // A dialog is not unmounted when it closes, so its form keeps whatever was
  // typed. Resetting on open is what makes "cancel, then reopen" mean cancel.
  React.useEffect(() => {
    if (open) {
      reset(initial.values);
      setFormError(null);
    }
  }, [open, initial, reset]);

  const ageBand = watch('ageBand');

  async function onSubmit(values: PersonFormValues) {
    setFormError(null);

    const result = isEdit
      ? await updatePersonAction(person.id, values, initial.preservedAttributes)
      : await createPersonAction(values);

    if (!result.ok) {
      for (const [field, message] of Object.entries(result.fieldErrors ?? {})) {
        if (field === 'code' || field === 'description' || field === 'ageBand') {
          setError(field, { type: 'server', message });
        }
      }
      // The API reports a duplicate pseudonym as a conflict rather than a field
      // error, and it is a field problem to whoever is looking at the form.
      if (result.code === 'PERSON_CODE_TAKEN') {
        setError('code', { type: 'server', message: result.message });
      } else {
        setFormError(result.message);
      }
      return;
    }

    notify.success(isEdit ? 'Subject updated' : 'Subject created', result.data.code);
    onOpenChange(false);
    onSaved?.(result.data);
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!isSubmitting) onOpenChange(next);
      }}
    >
      <DialogContent className="max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isEdit ? 'Edit subject' : 'New subject'}</DialogTitle>
          <DialogDescription>
            Subjects are pseudonymous by design. There is no name, email or contact field anywhere
            in this system — identify them by a code such as “Person A”.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={(event) => void handleSubmit(onSubmit)(event)} noValidate>
          <div className="space-y-5 px-6">
            {formError ? (
              <Alert variant="destructive">
                <AlertTriangle aria-hidden />
                <AlertDescription>{formError}</AlertDescription>
              </Alert>
            ) : null}

            <Field
              name="code"
              label="Code"
              error={errors.code?.message}
              hint="Unique within your own subjects. Two researchers may each have a “Person A”."
            >
              {(props) => (
                <Input
                  {...props}
                  {...register('code')}
                  maxLength={MAX_PERSON_CODE_LENGTH}
                  placeholder="Person A"
                  autoComplete="off"
                />
              )}
            </Field>

            <Field
              name="description"
              label="Description"
              error={errors.description?.message}
              hint="Cohort, study arm, or context. Never identifying information."
            >
              {(props) => (
                <Textarea
                  {...props}
                  {...register('description')}
                  rows={3}
                  placeholder="Control arm, recruited March 2026"
                />
              )}
            </Field>

            <Field
              name="ageBand"
              label="Age band"
              error={errors.ageBand?.message}
              hint="Banded rather than exact: an exact age is re-identifying in a small cohort."
            >
              {(props) => (
                <Select
                  value={ageBand}
                  onValueChange={(value) =>
                    setValue('ageBand', value as PersonFormValues['ageBand'], {
                      shouldDirty: true,
                    })
                  }
                >
                  <SelectTrigger id={props.id} aria-describedby={props['aria-describedby']}>
                    <SelectValue placeholder="Not recorded" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value={NONE_VALUE}>Not recorded</SelectItem>
                    {AGE_BANDS.map((band) => (
                      <SelectItem key={band} value={band}>
                        {AGE_BAND_LABELS[band]}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              )}
            </Field>

            <AttributesEditor
              fieldArray={attributes}
              register={register}
              errors={errors}
              disabled={isSubmitting}
            />
          </div>

          <DialogFooter className="pt-6">
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={isSubmitting} aria-busy={isSubmitting}>
              {isSubmitting ? <Loader2 className="animate-spin" aria-hidden /> : null}
              {isEdit ? 'Save changes' : 'Create subject'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
