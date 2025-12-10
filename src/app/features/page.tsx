"use client";

import { motion } from "framer-motion";
import {
  MessageSquare,
  TrendingUp,
  Users,
  Database,
  PenTool,
  Bell,
  Shield,
  ArrowRight,
  CheckCircle,
  Search,
  FileText,
  BarChart3,
  Zap,
  Target,
  BrainCircuit,
  LineChart,
} from "lucide-react";
import { LinkButton } from "@/components/ui/LinkButton";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";

const fadeInUp = {
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.5 },
};

const staggerContainer = {
  animate: {
    transition: {
      staggerChildren: 0.1,
    },
  },
};

const features = [
  {
    icon: MessageSquare,
    title: "AI Marketing Analyst",
    description: "Ask questions in plain English and get instant insights powered by Claude AI.",
    details: [
      "Natural language queries - no SQL required",
      "Real-time campaign performance analysis",
      "Compare facilities, campaigns, and time periods",
      "Identify top and worst performing keywords",
      "Get actionable recommendations instantly",
    ],
    examples: [
      '"What worked and didn\'t work to generate calls last week?"',
      '"Compare Forward Recovery vs Wellness Haven for September"',
      '"Which keywords are wasting money?"',
      '"Show top 5 performing campaigns by ROAS"',
    ],
  },
  {
    icon: BrainCircuit,
    title: "ML-Powered Call Prediction",
    description: "Predict which clicks will convert to calls with machine learning models.",
    details: [
      "XGBoost Classifier with 75-85% accuracy",
      "LightGBM Regressor for call volume forecasting",
      "Feature importance analysis",
      "Real-time prediction scoring",
      "Historical pattern recognition",
    ],
    examples: [
      '"Near me" keywords generate 3-5x more calls',
      "Predict daily call volume with confidence intervals",
      "Identify high-converting traffic sources",
      "Optimize bids based on conversion probability",
    ],
  },
  {
    icon: Users,
    title: "CRM Lead Management",
    description: "Track leads through the full lifecycle from first contact to admission.",
    details: [
      "303+ leads tracked with full history",
      "Status workflow: New → Contacted → VOB → Qualified → Admitted",
      "GCLID tracking links calls to campaigns",
      "504 calls with transcripts and demographics",
      "Automated lead scoring and prioritization",
    ],
    examples: [
      "View all leads from specific campaigns",
      "Track admission rates by source",
      "Analyze call quality and outcomes",
      "Manage VOB (Verification of Benefits) workflow",
    ],
  },
  {
    icon: BarChart3,
    title: "Campaign Analytics Dashboard",
    description: "Real-time KPIs across all your campaigns with deep historical data.",
    details: [
      "19 campaigns tracked simultaneously",
      "120+ days of historical data",
      "84,620+ keyword performance records",
      "Custom date range comparisons",
      "Export data in multiple formats",
    ],
    examples: [
      "Daily, weekly, monthly performance trends",
      "Cost per call by campaign and keyword",
      "Impression share and competitive metrics",
      "Quality score tracking and alerts",
    ],
  },
  {
    icon: PenTool,
    title: "AI Content Generation",
    description: "Generate SEO-optimized content that matches your brand voice.",
    details: [
      "Blog posts optimized for behavioral health SEO",
      "Google Ads copy (headlines, descriptions, sitelinks)",
      "Style matching to existing content",
      "Multiple variations for A/B testing",
      "Compliance-aware content suggestions",
    ],
    examples: [
      "Generate 10 headline variations for new campaign",
      "Create blog post outline for drug rehab topic",
      "Write compelling ad descriptions",
      "Suggest keyword-rich landing page copy",
    ],
  },
  {
    icon: Search,
    title: "Database Explorer",
    description: "Self-service data exploration without writing SQL.",
    details: [
      "Browse all tables and relationships",
      "Filter and sort any data field",
      "Export to CSV, Excel, or JSON",
      "Save and share custom queries",
      "Role-based access control",
    ],
    examples: [
      "Find all calls from California last month",
      "Export lead data for external analysis",
      "Create custom reports for stakeholders",
      "Audit data quality and completeness",
    ],
  },
  {
    icon: Bell,
    title: "Notification & Alert System",
    description: "Proactive campaign monitoring with customizable alerts.",
    details: [
      "Real-time performance change alerts",
      "Budget pacing notifications",
      "Quality score drops",
      "Conversion anomaly detection",
      "Scheduled report delivery",
    ],
    examples: [
      "Alert when CPA exceeds threshold",
      "Notify when daily budget is 80% spent",
      "Flag campaigns with declining performance",
      "Weekly digest of key metrics",
    ],
  },
  {
    icon: Shield,
    title: "Data Quality Validation",
    description: "Automated A-F grading for data health and integrity.",
    details: [
      "Completeness scoring for all records",
      "Duplicate detection and merging",
      "Data freshness monitoring",
      "Anomaly detection for outliers",
      "HIPAA compliance checks",
    ],
    examples: [
      "Identify leads missing contact info",
      "Flag duplicate phone numbers",
      "Alert on stale data older than 7 days",
      "Validate call transcript quality",
    ],
  },
];

export default function FeaturesPage() {
  return (
    <div className="overflow-hidden">
      {/* Hero Section */}
      <section className="relative py-20 lg:py-28 bg-gradient-radial">
        <div className="absolute inset-0 overflow-hidden">
          <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-cyan/10 rounded-full blur-3xl" />
          <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-primary/10 rounded-full blur-3xl" />
        </div>

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0 }}
            className="text-center max-w-3xl mx-auto"
          >
            <Badge variant="cyan" className="mb-6">
              <Zap className="w-3 h-3 mr-1" />
              Platform Features
            </Badge>
            <h1 className="text-4xl sm:text-5xl font-bold mb-6">
              Everything You Need to{" "}
              <span className="text-gradient">Dominate Your Market</span>
            </h1>
            <p className="text-lg text-foreground-muted mb-8">
              ClarionLabs.AI combines AI-powered analytics, machine learning predictions,
              and CRM functionality in one powerful platform built specifically for
              behavioral health facilities.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                Get a Demo
                <ArrowRight className="w-5 h-5 ml-2" />
              </LinkButton>
              <LinkButton href="/pricing" variant="outline" size="lg">
                View Pricing
              </LinkButton>
            </div>
          </motion.div>
        </div>
      </section>

      {/* Features Grid */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial="initial"
            whileInView="animate"
            viewport={{ once: true }}
            variants={staggerContainer}
            className="space-y-24"
          >
            {features.map((feature, index) => (
              <motion.div
                key={index}
                variants={fadeInUp}
                className={`grid lg:grid-cols-2 gap-12 items-center ${
                  index % 2 === 1 ? "lg:flex-row-reverse" : ""
                }`}
              >
                <div className={index % 2 === 1 ? "lg:order-2" : ""}>
                  <div className="flex items-center gap-3 mb-4">
                    <div className="w-12 h-12 rounded-lg bg-cyan/10 flex items-center justify-center">
                      <feature.icon className="w-6 h-6 text-cyan" />
                    </div>
                    <h2 className="text-2xl sm:text-3xl font-bold">{feature.title}</h2>
                  </div>
                  <p className="text-foreground-muted text-lg mb-6">
                    {feature.description}
                  </p>
                  <ul className="space-y-3 mb-6">
                    {feature.details.map((detail, i) => (
                      <li key={i} className="flex items-start gap-3">
                        <CheckCircle className="w-5 h-5 text-cyan shrink-0 mt-0.5" />
                        <span className="text-foreground-muted">{detail}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className={index % 2 === 1 ? "lg:order-1" : ""}>
                  <Card variant="glass" hover={false} className="p-6">
                    <CardHeader className="mb-0 pb-4 border-b border-white/10">
                      <CardTitle className="text-lg">Example Use Cases</CardTitle>
                    </CardHeader>
                    <CardContent className="pt-4">
                      <ul className="space-y-3">
                        {feature.examples.map((example, i) => (
                          <li
                            key={i}
                            className="flex items-start gap-3 text-sm text-foreground-muted"
                          >
                            <Target className="w-4 h-4 text-cyan shrink-0 mt-0.5" />
                            <span>{example}</span>
                          </li>
                        ))}
                      </ul>
                    </CardContent>
                  </Card>
                </div>
              </motion.div>
            ))}
          </motion.div>
        </div>
      </section>

      {/* Integration Section */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Integrations
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Works With Your <span className="text-gradient">Existing Tools</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              ClarionLabs.AI integrates seamlessly with the platforms you already use.
            </p>
          </motion.div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
            {[
              { name: "Google Ads", icon: LineChart },
              { name: "Google Analytics", icon: BarChart3 },
              { name: "CallRail", icon: Database },
              { name: "Salesforce", icon: Users },
            ].map((integration, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
              >
                <Card variant="glass" className="text-center py-8">
                  <CardContent>
                    <integration.icon className="w-10 h-10 text-cyan mx-auto mb-3" />
                    <p className="font-medium">{integration.name}</p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
          >
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Ready to See These Features{" "}
              <span className="text-gradient">In Action</span>?
            </h2>
            <p className="text-foreground-muted mb-8 max-w-2xl mx-auto">
              Schedule a personalized demo and see how ClarionLabs.AI can transform
              your marketing analytics.
            </p>
            <LinkButton href="/contact" variant="primary" size="lg" glow>
              Schedule Your Demo
              <ArrowRight className="w-5 h-5 ml-2" />
            </LinkButton>
          </motion.div>
        </div>
      </section>
    </div>
  );
}
