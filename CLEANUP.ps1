# Moves files that are no longer needed to ..\PRAMAAN-removed (nothing is permanently deleted).
$root = $PSScriptRoot
$bin  = Join-Path (Split-Path $root -Parent) "PRAMAAN-removed"
$old = @(
  ".venv_old","agents","app","engine","erp","new_statements","lock.txt",
  "FIX.ps1","FIX2.ps1","redo.py","remove_run.py","reset_data.py","why_mail.py","change_users.py",
  "fresh_start.py","make_test_data.py","new_sample.py","update_invoice_pdfs.py",
  "robot\results","robot\evidence","robot\.gitkeep",
  "data\checkpoints.db","data\checkpoints_before_robot.db","data\pramaan.db","data\pramaan_before_robot.db",
  "data\odoo_map.json","data\inbox_backup",
  "src\phase1_check_images.py","src\phase1_make_invoices.py","src\phase1_make_pdfs.py","src\phase1_make_statement.py","src\phase1b_make_raw_statements.py","src\phase2_check_odoo.py","src\phase2_load_odoo.py","src\phase4_check_agents.py","src\phase4_check_bedrock.py","src\phase4_run_workflow.py","src\phase5_attach_pdfs.py","src\phase5_create_user.py","src\phase5_run_app.py","src\phase5_verify_posting.py","src\phase6_check_mail.py","src\check_mail.py","src\redo.py","src\why_mail.py","src\pramaan_since.py","src\pramaan_invoice_pdf.py","src\__pycache__",
  "data\pramaan.db.backup-*"
)
$count = 0
foreach ($pattern in $old) {
  foreach ($item in @(Get-Item -Path (Join-Path $root $pattern) -Force -ErrorAction SilentlyContinue)) {
    $target = Join-Path $bin $item.FullName.Substring($root.Length + 1)
    New-Item -ItemType Directory -Force -Path (Split-Path $target -Parent) | Out-Null
    Move-Item -LiteralPath $item.FullName -Destination $target -Force
    $count++
  }
}
Write-Host "Moved $count item(s) to $bin. Delete that folder once everything works."
