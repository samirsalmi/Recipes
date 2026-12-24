import { Ingredient, RecipeStep } from '../models';
import { formatQuantity } from './ingredient-parser';

// Text <-> structure helpers for the recipe editor's two textareas (ingredients, steps).

/** Ingredients back to editable lines ("Sauce:" headers for groups). */
export function ingredientsToText(ingredients: Ingredient[]): string {
  const lines: string[] = [];
  let group: string | null = null;
  for (const ing of ingredients) {
    if (ing.group !== group) {
      group = ing.group;
      if (group) lines.push(`${lines.length ? '\n' : ''}${group}:`);
    }
    const qty = ing.quantity !== null ? formatQuantity(ing.quantity) : '';
    const unit = ing.unit && ing.unit !== 'piece' ? ing.unit : '';
    const head = [qty, unit, ing.name].filter(Boolean).join(' ');
    lines.push(`${head}${ing.note ? `, ${ing.note}` : ''}${ing.optional ? ' (optional)' : ''}`);
  }
  return lines.join('\n');
}

/** A step chunk that is only a short name ending in a colon ("Crust:") starts a group. */
const STEP_GROUP_HEADER = /^([^.!?:\n]{1,60}):$/;

/** Steps text -> step list. Blank lines separate steps; without blank lines, each line (or
 *  each "1." / "2)" numbered line) is a step. Leading numbering is stripped. A line that is
 *  only "Name:" (e.g. "Crust:") puts the steps after it in that group, like ingredient
 *  headers. Timers are not asked for: cooking mode detects them from the text. */
export function textToSteps(text: string): RecipeStep[] {
  const trimmed = text.trim();
  if (!trimmed) return [];
  const chunks = /\n\s*\n/.test(trimmed) ? trimmed.split(/\n\s*\n/) : trimmed.split(/\n/);
  const steps: RecipeStep[] = [];
  let group: string | null = null;
  for (const chunk of chunks) {
    const clean = chunk.replace(/\s*\n\s*/g, ' ').replace(/^\s*(step\s*)?\d+\s*[.):-]\s*/i, '').trim();
    if (!clean) continue;
    const header = STEP_GROUP_HEADER.exec(clean);
    if (header) {
      group = header[1].trim();
      continue;
    }
    steps.push(group ? { text: clean, timerMinutes: null, group } : { text: clean, timerMinutes: null });
  }
  return steps;
}

/** Steps back to editable text, with a "Name:" line where a group starts. */
export function stepsToText(steps: RecipeStep[]): string {
  const chunks: string[] = [];
  let group: string | null = null;
  for (const step of steps) {
    const next = step.group ?? null;
    if (next && next !== group) chunks.push(`${next}:`);
    group = next;
    chunks.push(step.text);
  }
  return chunks.join('\n\n');
}
