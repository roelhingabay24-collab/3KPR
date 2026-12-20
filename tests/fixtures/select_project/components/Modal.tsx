export function Modal({ open, onClose, children }: { open: boolean; onClose: () => void; children: React.ReactNode }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 bg-black/50" onClick={onClose}>
      <div className="mx-auto mt-24 max-w-md rounded bg-white p-6">{children}</div>
    </div>
  );
}
