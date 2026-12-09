/**
 * The TripPilot UI kit. Import everything from here: `import { Button, Ticket } from '@/ui'`.
 * Importing the barrel also loads the kit's shared stylesheet (overlay animations, the
 * date-picker skin).
 */
import './ui.css';

// Layout and surfaces
export { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from './Card';
export type { CardProps } from './Card';
export { Separator, Skeleton, Kbd } from './Misc';
export { Spinner } from './Spinner';
export type { SpinnerProps } from './Spinner';

// Actions
export { Button, buttonVariants } from './Button';
export type { ButtonProps } from './Button';
export { Chip } from './Chip';
export type { ChipProps } from './Chip';
export { SegmentedControl } from './SegmentedControl';
export type { SegmentedControlProps, SegmentedOption } from './SegmentedControl';

// Forms
export { Field, FieldGroup, Label } from './Field';
export type { FieldProps } from './Field';
export { Input, Textarea, controlSurface } from './Input';
export type { InputProps, TextareaProps } from './Input';
export { Select } from './Select';
export type { SelectProps, SelectOption } from './Select';
export { Switch } from './Switch';
export { Slider } from './Slider';
export { NumberStepper } from './NumberStepper';
export type { NumberStepperProps } from './NumberStepper';
export { DateRangePicker, summariseRange } from './DateRangePicker';
export type { DateRangePickerProps, DateRangeValue } from './DateRangePicker';

// Overlays
export {
  Dialog,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
  DialogFooter,
  DialogClose,
  Popover,
  PopoverTrigger,
  PopoverContent,
  PopoverAnchor,
  PopoverClose,
  Tooltip,
  TooltipProvider,
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuGroup,
} from './Overlays';
export { Toaster, toast } from './Toaster';

// Navigation and data display
export { Tabs, TabsList, TabsTrigger, TabsContent } from './Tabs';
export { Badge, Avatar, Progress, EmptyState, ErrorState } from './Display';
export type { BadgeProps, BadgeTone, BadgeVariant, AvatarProps, ProgressProps, EmptyStateProps, ErrorStateProps } from './Display';

// Icons: anywhere an icon is accepted, pass an element or a component.
export { renderIcon } from './icon';
export type { IconProp } from './icon';

// Signature components
export { Ticket } from './travel/Ticket';
export type { TicketProps } from './travel/Ticket';
export { Stamp } from './travel/Stamp';
export type { StampProps } from './travel/Stamp';
export { RouteLine } from './travel/RouteLine';
export type { RouteLineProps } from './travel/RouteLine';
export { Barcode } from './travel/Barcode';
export { DestinationArt, moodForCity, DESTINATION_MOODS } from './travel/DestinationArt';
export type { DestinationArtProps, DestinationMood } from './travel/DestinationArt';
export { BudgetRing } from './travel/BudgetRing';
export type { BudgetRingProps, BudgetSegment, BudgetTone } from './travel/BudgetRing';

// Brand
export { Logo, LogoMark } from './brand/Logo';
export { ThemeToggle } from './brand/ThemeToggle';
export { useTheme, setTheme } from './brand/useTheme';
export type { Theme, ResolvedTheme } from './brand/useTheme';
