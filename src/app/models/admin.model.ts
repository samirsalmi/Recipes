/** Admin page: settings of the video and photo recipe import (GET/PUT /api/admin/ai-settings).
 *  The AI key itself stays on the server (backend/.env) and is never sent here. */
export type AiEffort = 'low' | 'medium' | 'high';

export interface AiImportSettings {
  videoModel: string;
  photoModel: string;
  /** Model tried when the chosen one stays busy; '' = none. */
  fallbackModel: string;
  effort: AiEffort;
  maxPhotos: number;
  dailyLimit: number;
}

/** cheapest: the default; previous: an older model of the same kind; better: reads hard pages
 *  better but costs more per import. */
export type AiModelTier = 'cheapest' | 'previous' | 'better';

export interface AiModelOption {
  id: string;
  label: string;
  tier: AiModelTier;
}

export interface AiSettingsResponse {
  settings: AiImportSettings;
  defaults: AiImportSettings;
  modelOptions: AiModelOption[];
  keyConfigured: boolean;
}
