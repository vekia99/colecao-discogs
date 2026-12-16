import { useState, type ReactNode } from "react";
import "./FormFields.css";

/** Campos de formulário compartilhados pelas janelas de edição (álbum:
 * screens/EditorModal.tsx; faixa: screens/TrackEditorModal.tsx). Estilo
 * base vem das classes globais .form-* (styles/layout.css). */

/** "a, b, c" -> ["a", "b", "c"] */
function splitList(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function TextField({
  label,
  value,
  onChange,
  placeholder,
  inputMode,
  list,
  small,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  inputMode?: "numeric" | "text" | "url";
  list?: string;
  small?: boolean;
}) {
  return (
    <label className={`form-field${small ? " editor-field-small" : ""}`}>
      <span>{label}</span>
      <input
        className="form-input"
        type="text"
        value={value}
        placeholder={placeholder}
        inputMode={inputMode}
        list={list}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  );
}

/** Lista de texto (gêneros, estilos) editada como "a, b, c" — guarda o texto
 * digitado enquanto edita, pra vírgula/espaço não sumirem a cada tecla. */
export function ListTextField({ label, values, onChange }: { label: string; values: string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState(values.join(", "));
  return (
    <TextField
      label={label}
      value={text}
      onChange={(v) => {
        setText(v);
        onChange(splitList(v));
      }}
    />
  );
}

export function CoverField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [failed, setFailed] = useState(false);
  return (
    <div className="editor-cover">
      {value && !failed ? (
        <img className="editor-cover-img" src={value} alt="" onError={() => setFailed(true)} />
      ) : (
        <div className="editor-cover-img editor-cover-placeholder" aria-hidden="true">
          ♪
        </div>
      )}
      <TextField
        label="Endereço da capa (URL)"
        value={value}
        inputMode="url"
        placeholder="https://..."
        onChange={(v) => {
          setFailed(false);
          onChange(v);
        }}
      />
    </div>
  );
}

/** Lista repetível genérica (artistas, faixas, selos...): cada item num card
 * com botão de remover, e "+ adicionar" no fim. */
export function ItemList<T>({
  items,
  onChange,
  newItem,
  addLabel,
  render,
  canRemove = () => true,
}: {
  items: T[];
  onChange: (items: T[]) => void;
  newItem: () => T;
  addLabel: string;
  render: (item: T, set: (p: Partial<T>) => void) => ReactNode;
  canRemove?: (item: T) => boolean;
}) {
  return (
    <>
      {items.map((item, i) => (
        <div className="form-item editor-item" key={i}>
          <div className="editor-item-fields">{render(item, (p) => onChange(items.map((x, j) => (j === i ? { ...x, ...p } : x))))}</div>
          <button
            className="form-remove-btn"
            aria-label="Remover"
            disabled={!canRemove(item)}
            onClick={() => onChange(items.filter((_, j) => j !== i))}
          >
            🗑
          </button>
        </div>
      ))}
      <button className="form-add-btn" onClick={() => onChange([...items, newItem()])}>
        {addLabel}
      </button>
    </>
  );
}
