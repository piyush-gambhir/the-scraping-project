"use client";

import { Plus, X } from "lucide-react";

import { FIELD_TYPES, type FieldType, type SchemaField } from "@/lib/schemas";

export function FieldEditor({
  fields,
  onChange,
}: {
  fields: SchemaField[];
  onChange: (fields: SchemaField[]) => void;
}) {
  const update = (index: number, patch: Partial<SchemaField>) =>
    onChange(
      fields.map((field, position) =>
        position === index ? { ...field, ...patch } : field,
      ),
    );

  return (
    <div>
      <ul className="rows overflow-hidden rounded-xl">
        {fields.map((field, index) => {
          const label = field.name || `field ${index + 1}`;
          return (
            <li key={index} className="space-y-2 p-3">
              <div className="flex items-center gap-2">
                <input
                  aria-label={`Name of ${label}`}
                  value={field.name}
                  onChange={(event) =>
                    update(index, { name: event.target.value })
                  }
                  placeholder="field_name"
                  spellCheck={false}
                  className="field min-w-0 flex-1 font-mono text-sm!"
                />
                <select
                  aria-label={`Type of ${label}`}
                  value={field.type}
                  onChange={(event) =>
                    update(index, { type: event.target.value as FieldType })
                  }
                  className="field w-28!"
                >
                  {FIELD_TYPES.map((type) => (
                    <option key={type}>{type}</option>
                  ))}
                </select>
                <button
                  type="button"
                  aria-label={`Remove ${label}`}
                  onClick={() =>
                    onChange(fields.filter((_, position) => position !== index))
                  }
                  className="focus-ring grid size-9 shrink-0 place-items-center rounded-lg text-muted-foreground hover:bg-surface-3 hover:text-foreground"
                >
                  <X className="size-4" />
                </button>
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <input
                  aria-label={`Description of ${label}`}
                  value={field.description}
                  onChange={(event) =>
                    update(index, { description: event.target.value })
                  }
                  placeholder="What it means, in a few words"
                  className="field min-w-48 flex-1"
                />
                <label className="flex cursor-pointer items-center gap-2 pr-2 text-sm">
                  <input
                    type="checkbox"
                    checked={field.required}
                    onChange={(event) =>
                      update(index, { required: event.target.checked })
                    }
                    className="size-4 accent-brand"
                  />
                  Required
                </label>
              </div>
            </li>
          );
        })}
      </ul>
      <button
        type="button"
        onClick={() =>
          onChange([
            ...fields,
            { name: "", type: "string", description: "", required: false },
          ])
        }
        className="btn btn-secondary mt-3 h-10"
      >
        <Plus className="size-4" /> Add a field
      </button>
    </div>
  );
}
