import { useQuery } from '@tanstack/react-query'
import { FileSpreadsheet, FileUp } from 'lucide-react'
import { useState, type DragEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import RunBanner from '../components/RunBanner'
import { Button, Card, cx, Empty, Field, Loading, PageHeader, Select, Table } from '../components/ui'
import { useAction } from '../hooks/action'
import { useCampaigns, useSession } from '../hooks/session'
import { api } from '../services/api'
import { plural } from '../services/format'

interface Uploaded { id: number; filename: string; columns: string[]; total_rows: number; preview: string[][]; mapping: Record<string, string | null>; fields: Record<string, string> }
interface Checked {
  total: number; valid_count: number; invalid_count: number; duplicate_count: number; already_in_database: number; valid_sample: string[]
  invalid: { row: number; value: string; reason: string }[]; duplicates: { row: number; username: string; first_row: number }[]; warnings: { row: number; username: string; warnings: string[] }[]
}

export default function UploadList() {
  const { canEdit } = useSession()
  const { current, scope, campaigns, loading } = useCampaigns()
  const { setCampaignId } = useSession()
  const go = useNavigate()
  const [file, setFile] = useState<Uploaded | null>(null)
  const [mapping, setMapping] = useState<Record<string, string | null>>({})
  const [over, setOver] = useState(false)
  const upload = useAction((f: File) => api.upload<Uploaded>('/uploads', f), { after: (r) => { setFile(r); setMapping(r.mapping) } })
  const sample = useAction(async () => upload.mutateAsync(await api.file('/samples/influencers.csv', 'sample_influencers.csv')))
  const check = useQuery({ queryKey: ['check', file?.id, mapping], enabled: Boolean(file && mapping.username), queryFn: () => api.post<Checked>(`/uploads/${file!.id}/validate`, { mapping }), retry: false })
  const start = useAction(() => api.post<{ execution_id: string }>(`/campaigns/${current!.id}/process-upload`, { upload_id: file!.id, mapping }), { done: 'Processing started', after: () => { setFile(null); go('/outreach') } })
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) upload.mutate(e.dataTransfer.files[0]) }

  if (loading) return <Loading />
  if (!canEdit) return <Card><Empty title="You have view-only access" text="Ask an administrator for the manager role to upload lists." /></Card>
  const c = check.data
  return (
    <>
      <PageHeader title="Upload a list" text="Add Instagram handles you already have. Extra columns such as followers or niche are used too, and labelled as coming from your file." />
      <RunBanner campaignId={scope} />
      {!file ? (
        <Card>
          <label onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={drop}
            className={cx('grid cursor-pointer place-items-center rounded-lg border-2 border-dashed px-6 py-14 text-center focus-within:border-pine-600', over ? 'border-pine-600 bg-pine-50' : 'border-line hover:border-muted/50')}>
            <FileUp className="mb-3 size-8 text-pine-600" />
            <span className="text-base font-semibold">{upload.isPending ? 'Reading the file' : 'Drop a file here, or choose one'}</span>
            <span className="mt-1 text-muted">CSV or Excel (.xlsx), up to 10 MB and 10,000 rows</span>
            <input type="file" accept=".csv,.xlsx" className="sr-only" disabled={upload.isPending} onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = '' }} />
          </label>
          <p className="mt-4 text-center text-muted">No file at hand? <button className="font-medium text-pine-600 hover:underline" disabled={sample.isPending} onClick={() => sample.mutate(undefined)}>Use the sample list of 30 simulated handles</button></p>
        </Card>
      ) : (
        <div className="grid gap-5">
          <Card title={<span className="flex items-center gap-2"><FileSpreadsheet className="size-4 text-pine-600" />{file.filename}</span>} actions={<Button small onClick={() => setFile(null)}>Choose another file</Button>}>
            <p className="mb-3 text-muted">Match the columns in your file. Only the username is required.</p>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {Object.entries(file.fields).filter(([k]) => k === 'username' || file.columns.length > 1).map(([k, label]) => (
                <Field key={k} label={label}><Select value={mapping[k] ?? ''} onChange={(e) => setMapping({ ...mapping, [k]: e.target.value || null })}><option value="">Not in the file</option>{file.columns.map((col) => <option key={col}>{col}</option>)}</Select></Field>
              ))}
            </div>
          </Card>
          <Card title={`First rows of ${plural(file.total_rows, 'row')}`} flush>
            <Table label="Preview" head={file.columns}>{file.preview.map((r, i) => <tr key={i}>{r.map((v, j) => <td key={j} className="max-w-72 truncate">{v}</td>)}</tr>)}</Table>
          </Card>
          {check.error && <p role="alert" className="text-[#a5301c]">{check.error.message}</p>}
          {c && (
            <Card title="Check">
              <dl className="mb-4 flex flex-wrap gap-x-10 gap-y-3">
                {([['Ready to process', c.valid_count], ['Invalid', c.invalid_count], ['Duplicates removed', c.duplicate_count], ['Already in the database', c.already_in_database]] as const).map(([k, v]) => <div key={k}><dt className="text-muted">{k}</dt><dd className="text-xl font-semibold">{v.toLocaleString('en')}</dd></div>)}
              </dl>
              {(c.invalid.length > 0 || c.duplicates.length > 0 || c.warnings.length > 0) && (
                <details open className="rounded-md border border-line"><summary className="px-3 py-2 font-medium">Rows with problems</summary>
                  <div className="max-h-72 overflow-y-auto"><Table label="Rows with problems" head={['Row', 'Value', 'Problem']}>
                    {c.invalid.map((r) => <tr key={`i${r.row}`}><td>{r.row}</td><td>{r.value || <span className="text-muted">Empty</span>}</td><td>Invalid: {r.reason}</td></tr>)}
                    {c.duplicates.map((r) => <tr key={`d${r.row}`}><td>{r.row}</td><td>@{r.username}</td><td>Same as row {r.first_row}</td></tr>)}
                    {c.warnings.map((r) => <tr key={`w${r.row}`}><td>{r.row}</td><td>@{r.username}</td><td>{r.warnings.join('; ')}. The value is left out.</td></tr>)}
                  </Table></div></details>
              )}
              <div className="mt-5 flex flex-wrap items-end gap-3 border-t border-line pt-4">
                <Field label="Campaign" className="w-72"><Select value={current?.id ?? ''} onChange={(e) => setCampaignId(Number(e.target.value) || null)}><option value="">Choose a campaign</option>{campaigns.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
                <Button kind="primary" disabled={!current || !c.valid_count} busy={start.isPending} onClick={() => start.mutate(undefined)}>Process {plural(c.valid_count, 'influencer')}</Button>
                {!campaigns.length && <Link to="/campaigns/new" className="pb-2 font-medium text-pine-600 hover:underline">Create a campaign first</Link>}
              </div>
            </Card>
          )}
        </div>
      )}
    </>
  )
}
