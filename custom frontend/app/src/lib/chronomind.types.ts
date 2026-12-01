export interface ConfidenceMetrics {
  overall_score: number;
  model_probability: number;
  source_agreement: number;
  temporal_consistency: number;
}

export interface ChronoEvent {
  id: string;
  title: string;
  description: string;
  date_normalized: string;
  raw_date_string: string;
  people: string[];
  locations: string[];
  causes: string[];
  leads_to: string[];
  confidence?: ConfidenceMetrics | null;
  sources: string[];
  conflict_flag: boolean;
  related_context?: string | null;
  image_url?: string | null;
  key_facts: string[];
  relevance_score?: number | null;
  related_to?: string | null;
}

export interface DatasetFacets {
  total_count: number;
  min_year?: number | null;
  max_year?: number | null;
  available_actors: string[];
  available_locations: string[];
  detected_columns?: string[];
}

export interface ColumnMapping {
  date?: string;
  title?: string;
  description?: string;
  people?: string;
  locations?: string;
  source?: string;
}

export interface TimelineResponse {
  events: ChronoEvent[];
  topic?: string | null;
  summary?: string | null;
  thumbnail?: string | null;
  images: string[];
  dataset_id?: string | null;
  total_count?: number | null;
  page?: number | null;
  page_size?: number | null;
  facets?: DatasetFacets | null;
}

export interface TimelineFilterParams {
  datasetId: string;
  q?: string;
  startYear?: number;
  endYear?: number;
  actor?: string;
  location?: string;
  page?: number;
  pageSize?: number;
}
