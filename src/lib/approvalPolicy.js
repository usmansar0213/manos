// Consolidated Approval Policy — implementasi sederhana dari Bagian 14.4 BRD ManOs.
// Aksi berikut WAJIB melalui Approval Engine sebelum dieksekusi:
//   - mengirim email/pesan
//   - membuat atau mengubah entri kalender
//   - menghapus data
//   - membagikan dokumen
//   - menjalankan workflow otomatis baru yang belum pernah disetujui
//   - membuka media/URL/aplikasi eksternal

export const APPROVAL_REQUIRED_ACTIONS = [
  "send_email",
  "create_calendar_event",
  "update_calendar_event",
  "delete_data",
  "share_document",
  "run_new_automation",
  "open_media",
  "open_marketplace",
];

export function requiresApproval(actionType) {
  return APPROVAL_REQUIRED_ACTIONS.includes(actionType);
}

export function describeAction(actionType) {
  const labels = {
    send_email: "Mengirim email",
    create_calendar_event: "Membuat entri kalender",
    update_calendar_event: "Mengubah entri kalender",
    delete_data: "Menghapus data",
    share_document: "Membagikan dokumen",
    run_new_automation: "Menjalankan automation baru",
    open_media: "Membuka musik/video",
    open_marketplace: "Membuka marketplace",
  };
  return labels[actionType] || actionType;
}
