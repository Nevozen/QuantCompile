import { type FormEvent, useState } from "react";

import { ApiError } from "../api/client";
import type { ProjectInput } from "../api/queries";
import { Button, Field, TextArea, TextInput } from "./ui";

interface ProjectFormProps {
  initial?: ProjectInput;
  submitLabel: string;
  pending: boolean;
  error: unknown;
  onSubmit: (input: ProjectInput) => void;
  onCancel: () => void;
}

export function ProjectForm({
  initial = { name: "", description: "" },
  submitLabel,
  pending,
  error,
  onSubmit,
  onCancel,
}: ProjectFormProps) {
  const [name, setName] = useState(initial.name);
  const [description, setDescription] = useState(initial.description);
  const nameError =
    error instanceof ApiError && ["invalid_name", "invalid_request"].includes(error.code)
      ? error.message
      : undefined;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    onSubmit({ name: name.trim(), description: description.trim() });
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label="Name" error={nameError}>
        {(id, describedBy) => (
          <TextInput
            id={id}
            aria-describedby={describedBy}
            value={name}
            maxLength={200}
            required
            onChange={(event) => setName(event.target.value)}
          />
        )}
      </Field>
      <Field label="Description" hint="Optional. Research question, scope or notes.">
        {(id, describedBy) => (
          <TextArea
            id={id}
            aria-describedby={describedBy}
            value={description}
            maxLength={4000}
            onChange={(event) => setDescription(event.target.value)}
          />
        )}
      </Field>
      {error && !nameError ? (
        <p role="alert" className="text-sm text-red-700 dark:text-red-400">
          {error instanceof ApiError ? error.message : "The project could not be saved."}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" disabled={pending || !name.trim()}>
          {pending ? "Saving…" : submitLabel}
        </Button>
      </div>
    </form>
  );
}
