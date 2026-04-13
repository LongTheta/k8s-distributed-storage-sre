{{- define "dssre.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end }}

{{- define "dssre.fullname" -}}
{{- printf "%s" (include "dssre.name" .) -}}
{{- end }}

{{- define "dssre.labels" -}}
app.kubernetes.io/name: {{ include "dssre.name" . }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
