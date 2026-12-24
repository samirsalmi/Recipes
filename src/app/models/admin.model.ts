/** Admin page: settings of the video and photo recipe import (GET/PUT /api/admin/ai-settings).
 *  The AI key itself stays on the server (backend/.env) and is never sent here. */
export type AiEffort = 'low' | 'medium' | 'high';

export interface AiImportSettings {
  videoModel: string;
  photoModel: string;
  effort: AiEffort;
  maxPhotos: number;
  dailyLimit: number;
}

export interface AiModelOption {
  id: string;
  label: string;
  note: string;
  inputPrice: number;
  outputPrice: number;
}

export interface AiSettingsResponse {
  settings: AiImportSettings;
  defaults: AiImportSettings;
  modelOptions: AiModelOption[];
  keyConfigured: boolean;
}
