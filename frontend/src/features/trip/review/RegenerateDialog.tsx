import {
  Button,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/ui';

interface RegenerateDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Where focus goes when the dialog closes (the button that opened it). */
  onCloseAutoFocus?: (event: Event) => void;
  /** Plan the same request again as a new trip. */
  onConfirm: () => void;
}

/** A small, calm confirm: regenerating plans the trip again from the same request and opens the new one. */
export function RegenerateDialog({ open, onOpenChange, onCloseAutoFocus, onConfirm }: RegenerateDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent size="sm" onCloseAutoFocus={onCloseAutoFocus}>
        <DialogHeader>
          <DialogTitle>Plan this trip again?</DialogTitle>
          <DialogDescription>
            We search again from the same request and the same travel style, then open the new itinerary. This one
            stays in your trips.
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="secondary" onClick={() => onOpenChange(false)} autoFocus>
            Keep this plan
          </Button>
          <Button
            variant="primary"
            onClick={() => {
              onOpenChange(false);
              onConfirm();
            }}
          >
            Plan it again
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
