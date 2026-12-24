/** Admin page: settings of the video and photo recipe import (GET/PUT /api/admin/ai-settings).
 *  The AI key itself stays on the server (backend/.env) and is never sent here. */
export type AiEffort = 'low' | 'medium' | 'high';

export interface AiImportSettings {
  /** Reads a video link's text (captions, description). */
  videoModel: string;
  /** Watches the video itself (YouTube without a usable transcript, uploaded files); '' = never. */
  watchModel: string;
  maxVideoMb: number;
  maxVideoSeconds: number;
  photoModel: string;
  /** Model tried when the chosen one stays busy; '' = none. */
  fallbackModel: string;
  effort: AiEffort;
  /** Backup provider's model (Mistral), tried after Gemini stays busy; '' = off. */
  backupModel: string;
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

export interface AiBackupModelOption {
  id: string;
  label: string;
}

export interface AiSettingsResponse {
  settings: AiImportSettings;
  defaults: AiImportSettings;
  modelOptions: AiModelOption[];
  keyConfigured: boolean;
  backupModelOptions: AiBackupModelOption[];
  /** MISTRAL_API_KEY is set on the server (the backup is skipped without it). */
  backupKeyConfigured: boolean;
}

/** GET /recipes/import-limits: what the add-recipe page may send. */
export interface ImportLimits {
  maxPhotos: number;
  maxVideoMb: number;
  maxVideoSeconds: number;
  watchVideos: boolean;
}
