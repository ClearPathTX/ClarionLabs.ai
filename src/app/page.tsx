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
  Sparkles,
  BarChart3,
  Phone,
} from "lucide-react";
import { LinkButton } from "@/components/ui/LinkButton";
import { Card, CardContent } from "@/components/ui/Card";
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
    description:
      "Ask questions in plain English about your marketing data. Get instant insights powered by Claude AI.",
  },
  {
    icon: TrendingUp,
    title: "ML Call Prediction",
    description:
      "Predict call probability with 75-85% accuracy using XGBoost and LightGBM models.",
  },
  {
    icon: Users,
    title: "CRM Lead Management",
    description:
      "Track leads through the full lifecycle from first contact to admission.",
  },
  {
    icon: BarChart3,
    title: "Campaign Analytics",
    description:
      "Real-time KPIs across all your campaigns with 120+ days of historical data.",
  },
  {
    icon: PenTool,
    title: "AI Content Generation",
    description:
      "Generate SEO-optimized blog posts and Google Ads copy that matches your brand.",
  },
  {
    icon: Bell,
    title: "Smart Alerts",
    description:
      "Proactive campaign monitoring with customizable alerts for performance changes.",
  },
];

const stats = [
  { value: "19+", label: "Campaigns Tracked" },
  { value: "303+", label: "Leads Managed" },
  { value: "84K+", label: "Keyword Records" },
  { value: "85%", label: "Prediction Accuracy" },
];

const testimonials = [
  {
    quote:
      "ClarionLab.AI transformed how we understand our marketing performance. The AI analyst saves us hours every week.",
    author: "Sarah Johnson",
    role: "Marketing Director",
    company: "Wellness Recovery Center",
  },
  {
    quote:
      "The call prediction model helped us optimize our ad spend and increase admissions by 40%.",
    author: "Michael Chen",
    role: "CEO",
    company: "Forward Recovery",
  },
  {
    quote:
      "Finally, an analytics platform that understands the unique needs of behavioral health marketing.",
    author: "Emily Davis",
    role: "Digital Marketing Manager",
    company: "Serenity Treatment",
  },
];

export default function Home() {
  return (
    <div className="overflow-hidden">
      {/* Hero Section */}
      <section className="relative min-h-[90vh] flex items-center bg-gradient-radial">
        {/* Background Elements */}
        <div className="absolute inset-0 overflow-hidden">
          <div className="absolute top-1/4 left-1/4 w-96 h-96 bg-cyan/10 rounded-full blur-3xl" />
          <div className="absolute bottom-1/4 right-1/4 w-96 h-96 bg-primary/10 rounded-full blur-3xl" />
        </div>

        <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-20">
          <motion.div
            initial="initial"
            animate="animate"
            variants={staggerContainer}
            className="text-center max-w-4xl mx-auto"
          >
            <motion.div variants={fadeInUp}>
              <Badge variant="cyan" className="mb-6">
                <Sparkles className="w-3 h-3 mr-1" />
                AI-Powered Analytics for Behavioral Health
              </Badge>
            </motion.div>

            <motion.h1
              variants={fadeInUp}
              className="text-4xl sm:text-5xl lg:text-6xl font-bold mb-6"
            >
              Transform Your Marketing Data Into{" "}
              <span className="text-gradient">Actionable Insights</span>
            </motion.h1>

            <motion.p
              variants={fadeInUp}
              className="text-lg sm:text-xl text-foreground-muted mb-8 max-w-2xl mx-auto"
            >
              Stop guessing. Start knowing. ClarionLabs.AI uses AI to analyze your
              Google Ads campaigns and predict which leads will convert to
              admissions.
            </motion.p>

            <motion.div
              variants={fadeInUp}
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
            >
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                Get a Free Demo
                <ArrowRight className="w-5 h-5 ml-2" />
              </LinkButton>
              <LinkButton href="/features" variant="outline" size="lg">
                See Features
              </LinkButton>
            </motion.div>

            {/* Trust Badges */}
            <motion.div
              variants={fadeInUp}
              className="mt-12 flex flex-wrap items-center justify-center gap-6 text-sm text-foreground-muted"
            >
              <div className="flex items-center gap-2">
                <Shield className="w-5 h-5 text-cyan" />
                HIPAA Compliant
              </div>
              <div className="flex items-center gap-2">
                <CheckCircle className="w-5 h-5 text-cyan" />
                SOC 2 Certified
              </div>
              <div className="flex items-center gap-2">
                <Database className="w-5 h-5 text-cyan" />
                Secure Data
              </div>
            </motion.div>
          </motion.div>
        </div>
      </section>

      {/* Stats Section */}
      <section className="py-16 bg-surface border-y border-white/10">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0 }}
            whileInView={{ opacity: 1 }}
            viewport={{ once: true }}
            transition={{ duration: 0.5 }}
            className="grid grid-cols-2 md:grid-cols-4 gap-8"
          >
            {stats.map((stat, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
                className="text-center"
              >
                <div className="text-3xl sm:text-4xl font-bold text-cyan mb-2">
                  {stat.value}
                </div>
                <div className="text-sm text-foreground-muted">{stat.label}</div>
              </motion.div>
            ))}
          </motion.div>
        </div>
      </section>

      {/* Features Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Features
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Everything You Need to{" "}
              <span className="text-gradient">Optimize Your Marketing</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              Purpose-built for behavioral health facilities, ClarionLabs.AI combines
              AI analytics, machine learning predictions, and CRM functionality
              in one powerful platform.
            </p>
          </motion.div>

          <motion.div
            initial="initial"
            whileInView="animate"
            viewport={{ once: true }}
            variants={staggerContainer}
            className="grid md:grid-cols-2 lg:grid-cols-3 gap-6"
          >
            {features.map((feature, index) => (
              <motion.div key={index} variants={fadeInUp}>
                <Card variant="glass" className="h-full">
                  <CardContent>
                    <div className="w-12 h-12 rounded-lg bg-cyan/10 flex items-center justify-center mb-4">
                      <feature.icon className="w-6 h-6 text-cyan" />
                    </div>
                    <h3 className="text-lg font-semibold mb-2">{feature.title}</h3>
                    <p className="text-foreground-muted text-sm">
                      {feature.description}
                    </p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mt-12"
          >
            <LinkButton href="/features" variant="outline">
              View All Features
              <ArrowRight className="w-4 h-4 ml-2" />
            </LinkButton>
          </motion.div>
        </div>
      </section>

      {/* How It Works Preview */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              How It Works
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              From Data to <span className="text-gradient">Decisions</span> in
              Minutes
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              Get started in three simple steps and transform your marketing
              analytics workflow.
            </p>
          </motion.div>

          <div className="grid md:grid-cols-3 gap-8">
            {[
              {
                step: "01",
                title: "Connect Your Data",
                description:
                  "Link your Google Ads account and CRM. We securely sync your campaign and lead data.",
              },
              {
                step: "02",
                title: "Ask Questions",
                description:
                  "Use natural language to query your data. No SQL required. Just ask like you're talking to an analyst.",
              },
              {
                step: "03",
                title: "Get Insights",
                description:
                  "Receive actionable recommendations, predictions, and alerts to optimize your campaigns.",
              },
            ].map((item, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
                className="relative"
              >
                <div className="text-6xl font-bold text-cyan/20 mb-4">
                  {item.step}
                </div>
                <h3 className="text-xl font-semibold mb-2">{item.title}</h3>
                <p className="text-foreground-muted">{item.description}</p>
                {index < 2 && (
                  <div className="hidden md:block absolute top-8 right-0 translate-x-1/2">
                    <ArrowRight className="w-6 h-6 text-cyan/40" />
                  </div>
                )}
              </motion.div>
            ))}
          </div>

          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mt-12"
          >
            <LinkButton href="/how-it-works" variant="outline">
              Learn More
              <ArrowRight className="w-4 h-4 ml-2" />
            </LinkButton>
          </motion.div>
        </div>
      </section>

      {/* Testimonials Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Testimonials
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Trusted by <span className="text-gradient">Leading Facilities</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              See what behavioral health marketing professionals say about
              ClarionLab.AI.
            </p>
          </motion.div>

          <motion.div
            initial="initial"
            whileInView="animate"
            viewport={{ once: true }}
            variants={staggerContainer}
            className="grid md:grid-cols-3 gap-6"
          >
            {testimonials.map((testimonial, index) => (
              <motion.div key={index} variants={fadeInUp}>
                <Card variant="glass" className="h-full">
                  <CardContent className="flex flex-col h-full">
                    <p className="text-foreground-muted mb-6 flex-grow">
                      &ldquo;{testimonial.quote}&rdquo;
                    </p>
                    <div>
                      <div className="font-semibold">{testimonial.author}</div>
                      <div className="text-sm text-foreground-muted">
                        {testimonial.role}, {testimonial.company}
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </motion.div>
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
              Ready to Transform Your{" "}
              <span className="text-gradient">Marketing Analytics</span>?
            </h2>
            <p className="text-foreground-muted mb-8 max-w-2xl mx-auto">
              Join leading behavioral health facilities using ClarionLabs.AI to
              optimize their Google Ads campaigns and increase admissions.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                Schedule a Demo
                <Phone className="w-5 h-5 ml-2" />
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
