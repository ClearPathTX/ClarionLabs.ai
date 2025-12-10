"use client";

import { motion } from "framer-motion";
import {
  Link2,
  MessageSquare,
  Lightbulb,
  BarChart3,
  ArrowRight,
  CheckCircle,
  Database,
  Shield,
  Zap,
  RefreshCw,
  BrainCircuit,
  TrendingUp,
} from "lucide-react";
import { LinkButton } from "@/components/ui/LinkButton";
import { Card, CardContent } from "@/components/ui/Card";
import { Badge } from "@/components/ui/Badge";

const fadeInUp = {
  initial: { opacity: 0, y: 20 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.5 },
};

const steps = [
  {
    number: "01",
    icon: Link2,
    title: "Connect Your Data Sources",
    description:
      "Link your Google Ads account and CRM in minutes. Our secure OAuth integration pulls your campaign data automatically.",
    details: [
      "One-click Google Ads connection",
      "CRM integration (Salesforce, HubSpot, custom)",
      "Call tracking integration (CallRail, etc.)",
      "Historical data import up to 2 years",
    ],
    visual: "Data flows securely from your platforms into ClarionLabs.AI",
  },
  {
    number: "02",
    icon: RefreshCw,
    title: "Automatic Data Processing",
    description:
      "Our ML pipeline automatically cleans, normalizes, and enriches your data. No manual work required.",
    details: [
      "Real-time data synchronization",
      "Automated GCLID matching",
      "Lead deduplication and merging",
      "Data quality scoring (A-F grades)",
    ],
    visual: "Raw data transforms into structured, analyzable insights",
  },
  {
    number: "03",
    icon: BrainCircuit,
    title: "AI Analysis & Predictions",
    description:
      "Claude AI and ML models analyze your data to find patterns and predict outcomes humans would miss.",
    details: [
      "XGBoost call prediction (75-85% accuracy)",
      "Campaign performance patterns",
      "Keyword opportunity identification",
      "Anomaly and trend detection",
    ],
    visual: "AI continuously learns from your data to improve predictions",
  },
  {
    number: "04",
    icon: MessageSquare,
    title: "Ask Questions Naturally",
    description:
      "Simply type questions in plain English. No SQL, no complex filters. Just ask like you're talking to a marketing analyst.",
    details: [
      '"What campaigns drove the most calls last week?"',
      '"Compare performance across all facilities"',
      '"Which keywords should I pause?"',
      '"Show me trends for the past 90 days"',
    ],
    visual: "Natural language interface understands context and intent",
  },
  {
    number: "05",
    icon: Lightbulb,
    title: "Get Actionable Insights",
    description:
      "Receive clear recommendations backed by data. Know exactly what to do and why.",
    details: [
      "Specific bid adjustment recommendations",
      "Budget reallocation suggestions",
      "Keyword additions and negatives",
      "Ad copy improvement ideas",
    ],
    visual: "Insights translate directly into campaign optimizations",
  },
  {
    number: "06",
    icon: TrendingUp,
    title: "Track & Iterate",
    description:
      "Monitor the impact of your changes. ClarionLab.AI tracks before/after performance automatically.",
    details: [
      "Change tracking and attribution",
      "A/B test performance comparison",
      "Automated alerting on significant changes",
      "Weekly performance digests",
    ],
    visual: "Continuous improvement loop drives better results over time",
  },
];

const architectureFeatures = [
  {
    icon: Shield,
    title: "HIPAA Compliant",
    description: "End-to-end encryption and BAA available for all plans",
  },
  {
    icon: Database,
    title: "SOC 2 Type II",
    description: "Enterprise-grade security controls and auditing",
  },
  {
    icon: Zap,
    title: "Real-Time Sync",
    description: "Data updates every 15 minutes from all sources",
  },
  {
    icon: RefreshCw,
    title: "99.9% Uptime",
    description: "Reliable infrastructure with automatic failover",
  },
];

export default function HowItWorksPage() {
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
              How It Works
            </Badge>
            <h1 className="text-4xl sm:text-5xl font-bold mb-6">
              From Raw Data to{" "}
              <span className="text-gradient">Actionable Insights</span>
            </h1>
            <p className="text-lg text-foreground-muted mb-8">
              See how ClarionLabs.AI transforms your marketing data into clear,
              actionable recommendations in six simple steps.
            </p>
          </motion.div>
        </div>
      </section>

      {/* Steps Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="relative">
            {/* Vertical Line */}
            <div className="absolute left-8 top-0 bottom-0 w-0.5 bg-gradient-to-b from-cyan via-primary to-cyan/20 hidden md:block" />

            <div className="space-y-16">
              {steps.map((step, index) => (
                <motion.div
                  key={index}
                  initial={{ opacity: 0, x: -20 }}
                  whileInView={{ opacity: 1, x: 0 }}
                  viewport={{ once: true }}
                  transition={{ delay: index * 0.1 }}
                  className="relative"
                >
                  <div className="flex gap-8">
                    {/* Step Number */}
                    <div className="relative shrink-0 hidden md:block">
                      <div className="w-16 h-16 rounded-full bg-surface border-2 border-cyan flex items-center justify-center glow-sm">
                        <step.icon className="w-7 h-7 text-cyan" />
                      </div>
                    </div>

                    {/* Content */}
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-3">
                        <span className="text-cyan font-mono text-sm">
                          Step {step.number}
                        </span>
                      </div>
                      <h3 className="text-2xl font-bold mb-3">{step.title}</h3>
                      <p className="text-foreground-muted mb-6">
                        {step.description}
                      </p>

                      <Card variant="glass" hover={false}>
                        <CardContent className="p-6">
                          <ul className="space-y-3">
                            {step.details.map((detail, i) => (
                              <li key={i} className="flex items-start gap-3">
                                <CheckCircle className="w-5 h-5 text-cyan shrink-0 mt-0.5" />
                                <span className="text-foreground-muted text-sm">
                                  {detail}
                                </span>
                              </li>
                            ))}
                          </ul>
                        </CardContent>
                      </Card>
                    </div>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Architecture Section */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Platform Architecture
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Built for <span className="text-gradient">Enterprise Scale</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              ClarionLabs.AI is built on modern, secure infrastructure designed to
              handle the needs of behavioral health organizations.
            </p>
          </motion.div>

          <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-6 mb-16">
            {architectureFeatures.map((feature, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
              >
                <Card variant="glass" className="text-center h-full">
                  <CardContent className="py-8">
                    <div className="w-14 h-14 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-4">
                      <feature.icon className="w-7 h-7 text-cyan" />
                    </div>
                    <h3 className="font-semibold mb-2">{feature.title}</h3>
                    <p className="text-sm text-foreground-muted">
                      {feature.description}
                    </p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>

          {/* Architecture Diagram */}
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
          >
            <Card variant="glass" hover={false} className="p-8">
              <div className="grid md:grid-cols-3 gap-8">
                <div className="text-center">
                  <div className="text-sm font-mono text-cyan mb-4">
                    DATA SOURCES
                  </div>
                  <div className="space-y-3">
                    {["Google Ads", "Google Analytics", "CRM", "Call Tracking"].map(
                      (source) => (
                        <div
                          key={source}
                          className="bg-surface-light px-4 py-2 rounded-lg text-sm"
                        >
                          {source}
                        </div>
                      )
                    )}
                  </div>
                </div>

                <div className="text-center flex flex-col justify-center">
                  <div className="text-sm font-mono text-cyan mb-4">
                    CLEARPATH ENGINE
                  </div>
                  <div className="bg-cyan/10 border border-cyan/30 rounded-xl p-6">
                    <div className="space-y-2 text-sm">
                      <div>Data Pipeline</div>
                      <ArrowRight className="w-4 h-4 mx-auto text-cyan" />
                      <div>ML Models</div>
                      <ArrowRight className="w-4 h-4 mx-auto text-cyan" />
                      <div>Claude AI</div>
                    </div>
                  </div>
                </div>

                <div className="text-center">
                  <div className="text-sm font-mono text-cyan mb-4">OUTPUTS</div>
                  <div className="space-y-3">
                    {["Dashboards", "Predictions", "Insights", "Alerts"].map(
                      (output) => (
                        <div
                          key={output}
                          className="bg-surface-light px-4 py-2 rounded-lg text-sm"
                        >
                          {output}
                        </div>
                      )
                    )}
                  </div>
                </div>
              </div>
            </Card>
          </motion.div>
        </div>
      </section>

      {/* FAQ Preview */}
      <section className="py-20 lg:py-28">
        <div className="max-w-3xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-12"
          >
            <Badge variant="cyan" className="mb-4">
              FAQ
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Common <span className="text-gradient">Questions</span>
            </h2>
          </motion.div>

          <div className="space-y-4">
            {[
              {
                q: "How long does setup take?",
                a: "Most customers are up and running within 24 hours. Google Ads connection is instant, and historical data import typically completes overnight.",
              },
              {
                q: "Do I need technical expertise?",
                a: "Not at all. ClarionLabs.AI is designed for marketing professionals, not data scientists. If you can type a question, you can use ClarionLabs.AI.",
              },
              {
                q: "Is my data secure?",
                a: "Yes. We're HIPAA compliant and SOC 2 Type II certified. All data is encrypted at rest and in transit, and we offer BAA agreements for healthcare organizations.",
              },
              {
                q: "Can I export my data?",
                a: "Absolutely. You can export any data to CSV, Excel, or JSON at any time. Your data is always yours.",
              },
            ].map((faq, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 10 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
              >
                <Card variant="glass" hover={false}>
                  <CardContent className="p-6">
                    <h3 className="font-semibold mb-2">{faq.q}</h3>
                    <p className="text-foreground-muted text-sm">{faq.a}</p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* CTA Section */}
      <section className="py-20 lg:py-28 bg-gradient-radial">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8 text-center">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
          >
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Ready to Get <span className="text-gradient">Started</span>?
            </h2>
            <p className="text-foreground-muted mb-8 max-w-2xl mx-auto">
              See ClarionLabs.AI in action with a personalized demo for your facility.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                Schedule a Demo
                <ArrowRight className="w-5 h-5 ml-2" />
              </LinkButton>
              <LinkButton href="/pricing" variant="outline" size="lg">
                View Pricing
              </LinkButton>
            </div>
          </motion.div>
        </div>
      </section>
    </div>
  );
}
