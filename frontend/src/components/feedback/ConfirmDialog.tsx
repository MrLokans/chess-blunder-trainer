import { useRef } from 'preact/hooks';
import { Modal } from './Modal';
import { Button } from '../primitives/Button';

export interface ConfirmDialogAction {
  label: string;
  destructive?: boolean;
  onConfirm: () => void;
}

export interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  message: string;
  confirmLabel: string;
  cancelLabel: string;
  destructive?: boolean;
  onConfirm: () => void;
  secondaryAction?: ConfirmDialogAction;
}

export function ConfirmDialog({
  open,
  onClose,
  title,
  message,
  confirmLabel,
  cancelLabel,
  destructive = false,
  onConfirm,
  secondaryAction,
}: ConfirmDialogProps) {
  const confirmRef = useRef<HTMLButtonElement>(null);

  const handleConfirm = () => {
    onConfirm();
    onClose();
  };

  const handleSecondary = () => {
    if (secondaryAction) {
      secondaryAction.onConfirm();
      onClose();
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={title} size="sm" initialFocusRef={confirmRef}>
      <p class="confirm-dialog__message">{message}</p>
      <div class="confirm-dialog__actions">
        <Button variant="ghost" onClick={onClose} testId="confirm-dialog-cancel">
          {cancelLabel}
        </Button>
        {secondaryAction && (
          <Button
            variant={secondaryAction.destructive ? 'danger' : 'secondary'}
            onClick={handleSecondary}
            testId="confirm-dialog-secondary"
          >
            {secondaryAction.label}
          </Button>
        )}
        <Button
          ref={confirmRef}
          variant={destructive ? 'danger' : 'primary'}
          onClick={handleConfirm}
          testId="confirm-dialog-confirm"
        >
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
