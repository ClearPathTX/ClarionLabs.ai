import type { AnalystBlock } from '../../../types/analystBlocks'
import { HeadlineBlockView } from './HeadlineBlockView'
import { KpiBlockView } from './KpiBlockView'
import { TableBlockView } from './TableBlockView'
import { ChartBlockView } from './ChartBlockView'
import { RecommendationsBlockView } from './RecommendationsBlockView'
import { DataSummaryBlockView } from './DataSummaryBlockView'
import { MethodologyCalloutBlockView } from './MethodologyCalloutBlockView'
import { KeyTakeawaysBlockView } from './KeyTakeawaysBlockView'
import { ComparisonSummaryBlockView } from './ComparisonSummaryBlockView'
import { TrendSummaryBlockView } from './TrendSummaryBlockView'
import {
  ConversationalBridgeView,
  ConversationalOpenerView,
  ConversationalOutroView,
} from './ConversationalBlockView'

interface BlockDispatcherProps {
  block: AnalystBlock
  projectId: number | null
  /** Project display name — surfaced in the pin-success toast. */
  projectName?: string | null
  sourceMessageId?: number
  sourceConversationId?: number
  /** Optional callback for the pin-toast "View" button — opens the right
   *  rail and scrolls the new pin into view. Wired by AnalystV3. */
  onViewPinned?: () => void
}

export function BlockDispatcher(props: BlockDispatcherProps) {
  switch (props.block.block_type) {
    case 'headline':
      return <HeadlineBlockView {...props} block={props.block} />
    case 'kpi':
      return <KpiBlockView {...props} block={props.block} />
    case 'table':
      return <TableBlockView {...props} block={props.block} />
    case 'chart':
      return <ChartBlockView {...props} block={props.block} />
    case 'recommendations':
      return <RecommendationsBlockView {...props} block={props.block} />
    case 'data_summary':
      return <DataSummaryBlockView {...props} block={props.block} />
    case 'methodology_callout':
      return <MethodologyCalloutBlockView {...props} block={props.block} />
    case 'takeaways':
      return <KeyTakeawaysBlockView {...props} block={props.block} />
    case 'comparison_summary':
      return <ComparisonSummaryBlockView {...props} block={props.block} />
    case 'trend_summary':
      return <TrendSummaryBlockView {...props} block={props.block} />
    case 'follow_up_chips':
      // Phase 5 Track C1 — chips are rendered inside MessageBubble
      // (not as a standalone card), so the dispatcher is a no-op here.
      return null
    case 'conversational_opener':
      return <ConversationalOpenerView block={props.block} />
    case 'conversational_bridge':
      return <ConversationalBridgeView block={props.block} />
    case 'conversational_outro':
      return <ConversationalOutroView block={props.block} />
    default:
      return null
  }
}
