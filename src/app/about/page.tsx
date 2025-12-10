"use client";

import { motion } from "framer-motion";
import {
  Target,
  Heart,
  Lightbulb,
  Users,
  Shield,
  TrendingUp,
  ArrowRight,
  Compass,
  Award,
  Globe,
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

const values = [
  {
    icon: Heart,
    title: "Mission-Driven",
    description:
      "We believe behavioral health facilities deserve tools built specifically for their unique challenges and mission.",
  },
  {
    icon: Lightbulb,
    title: "Innovation",
    description:
      "We continuously push the boundaries of AI and ML to deliver insights that were previously impossible to obtain.",
  },
  {
    icon: Shield,
    title: "Trust & Security",
    description:
      "HIPAA compliance and data security aren't afterthoughts—they're foundational to everything we build.",
  },
  {
    icon: Users,
    title: "Partnership",
    description:
      "We succeed when our customers succeed. Your growth is our growth, and we're committed to your outcomes.",
  },
];

const milestones = [
  {
    year: "2022",
    title: "Founded",
    description: "ClarionLabs.AI was founded with a mission to transform behavioral health marketing.",
  },
  {
    year: "2023",
    title: "First 50 Customers",
    description: "Reached our first 50 behavioral health facilities using the platform.",
  },
  {
    year: "2023",
    title: "ML Launch",
    description: "Launched ML-powered call prediction with 85% accuracy.",
  },
  {
    year: "2024",
    title: "AI Analyst",
    description: "Introduced Claude-powered natural language analytics.",
  },
  {
    year: "2024",
    title: "100+ Facilities",
    description: "Now serving over 100 behavioral health facilities nationwide.",
  },
];

const team = [
  {
    name: "Alex Rivera",
    role: "CEO & Co-Founder",
    bio: "Former VP of Marketing at a behavioral health network. 15+ years in healthcare marketing.",
  },
  {
    name: "Jordan Kim",
    role: "CTO & Co-Founder",
    bio: "Ex-Google engineer specializing in ML and analytics. Built multiple healthcare SaaS platforms.",
  },
  {
    name: "Sam Chen",
    role: "Head of Product",
    bio: "Product leader with experience at HubSpot and Salesforce. Passionate about user-centric design.",
  },
  {
    name: "Taylor Martinez",
    role: "Head of Customer Success",
    bio: "10+ years helping behavioral health organizations optimize their marketing operations.",
  },
];

const stats = [
  { value: "100+", label: "Facilities Served" },
  { value: "50M+", label: "Ad Spend Optimized" },
  { value: "85%", label: "Prediction Accuracy" },
  { value: "40%", label: "Avg. ROAS Improvement" },
];

export default function AboutPage() {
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
              <Compass className="w-3 h-3 mr-1" />
              About ClarionLabs.AI
            </Badge>
            <h1 className="text-4xl sm:text-5xl font-bold mb-6">
              Helping Behavioral Health Facilities{" "}
              <span className="text-gradient">Find Their Path</span>
            </h1>
            <p className="text-lg text-foreground-muted">
              We&apos;re on a mission to transform how behavioral health facilities
              understand and optimize their marketing, helping more people find
              the treatment they need.
            </p>
          </motion.div>
        </div>
      </section>

      {/* Mission Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid lg:grid-cols-2 gap-12 items-center">
            <motion.div
              initial={{ opacity: 0, x: -20 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
            >
              <Badge variant="cyan" className="mb-4">
                Our Mission
              </Badge>
              <h2 className="text-3xl sm:text-4xl font-bold mb-6">
                Empowering Facilities to{" "}
                <span className="text-gradient">Help More People</span>
              </h2>
              <p className="text-foreground-muted mb-6">
                Every day, millions of people search for help with addiction and
                mental health challenges. Behavioral health facilities do
                life-saving work, but too often struggle with fragmented
                marketing data and tools that weren&apos;t built for their unique
                needs.
              </p>
              <p className="text-foreground-muted mb-6">
                We founded ClarionLabs.AI because we believe these facilities deserve
                better. By combining AI, machine learning, and deep healthcare
                marketing expertise, we help facilities optimize their marketing
                spend so they can focus on what matters most: helping people
                recover.
              </p>
              <div className="flex items-center gap-4">
                <Target className="w-12 h-12 text-cyan" />
                <div>
                  <div className="font-semibold">Our Goal</div>
                  <div className="text-foreground-muted text-sm">
                    Help 1,000 facilities optimize their marketing by 2026
                  </div>
                </div>
              </div>
            </motion.div>

            <motion.div
              initial={{ opacity: 0, x: 20 }}
              whileInView={{ opacity: 1, x: 0 }}
              viewport={{ once: true }}
            >
              <Card variant="glass" hover={false} className="p-8">
                <div className="grid grid-cols-2 gap-8">
                  {stats.map((stat, index) => (
                    <div key={index} className="text-center">
                      <div className="text-3xl sm:text-4xl font-bold text-cyan mb-2">
                        {stat.value}
                      </div>
                      <div className="text-sm text-foreground-muted">
                        {stat.label}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>
            </motion.div>
          </div>
        </div>
      </section>

      {/* Values Section */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Our Values
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              What Drives <span className="text-gradient">Us</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              These principles guide everything we do at ClarionLabs.AI.
            </p>
          </motion.div>

          <motion.div
            initial="initial"
            whileInView="animate"
            viewport={{ once: true }}
            variants={staggerContainer}
            className="grid md:grid-cols-2 lg:grid-cols-4 gap-6"
          >
            {values.map((value, index) => (
              <motion.div key={index} variants={fadeInUp}>
                <Card variant="glass" className="h-full text-center">
                  <CardContent className="py-8">
                    <div className="w-14 h-14 rounded-full bg-cyan/10 flex items-center justify-center mx-auto mb-4">
                      <value.icon className="w-7 h-7 text-cyan" />
                    </div>
                    <h3 className="font-semibold mb-2">{value.title}</h3>
                    <p className="text-sm text-foreground-muted">
                      {value.description}
                    </p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </motion.div>
        </div>
      </section>

      {/* Timeline Section */}
      <section className="py-20 lg:py-28">
        <div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Our Journey
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Building the Future of{" "}
              <span className="text-gradient">Healthcare Marketing</span>
            </h2>
          </motion.div>

          <div className="relative">
            {/* Vertical Line */}
            <div className="absolute left-4 md:left-1/2 top-0 bottom-0 w-0.5 bg-gradient-to-b from-cyan via-primary to-cyan/20 -translate-x-1/2" />

            <div className="space-y-12">
              {milestones.map((milestone, index) => (
                <motion.div
                  key={index}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ delay: index * 0.1 }}
                  className={`relative flex items-center ${
                    index % 2 === 0 ? "md:flex-row" : "md:flex-row-reverse"
                  }`}
                >
                  {/* Dot */}
                  <div className="absolute left-4 md:left-1/2 w-4 h-4 rounded-full bg-cyan border-4 border-background -translate-x-1/2 glow-sm" />

                  {/* Content */}
                  <div
                    className={`ml-12 md:ml-0 md:w-1/2 ${
                      index % 2 === 0 ? "md:pr-12 md:text-right" : "md:pl-12"
                    }`}
                  >
                    <div className="text-cyan font-mono text-sm mb-1">
                      {milestone.year}
                    </div>
                    <h3 className="text-xl font-semibold mb-2">
                      {milestone.title}
                    </h3>
                    <p className="text-foreground-muted text-sm">
                      {milestone.description}
                    </p>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Team Section */}
      <section className="py-20 lg:py-28 bg-surface">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-16"
          >
            <Badge variant="cyan" className="mb-4">
              Leadership
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Meet the <span className="text-gradient">Team</span>
            </h2>
            <p className="text-foreground-muted max-w-2xl mx-auto">
              We bring together expertise in healthcare marketing, AI/ML, and
              enterprise software.
            </p>
          </motion.div>

          <motion.div
            initial="initial"
            whileInView="animate"
            viewport={{ once: true }}
            variants={staggerContainer}
            className="grid md:grid-cols-2 lg:grid-cols-4 gap-6"
          >
            {team.map((member, index) => (
              <motion.div key={index} variants={fadeInUp}>
                <Card variant="glass" className="h-full text-center">
                  <CardContent className="py-8">
                    <div className="w-20 h-20 rounded-full bg-gradient-to-br from-cyan/20 to-primary/20 flex items-center justify-center mx-auto mb-4">
                      <Users className="w-10 h-10 text-cyan" />
                    </div>
                    <h3 className="font-semibold mb-1">{member.name}</h3>
                    <div className="text-cyan text-sm mb-3">{member.role}</div>
                    <p className="text-sm text-foreground-muted">{member.bio}</p>
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </motion.div>
        </div>
      </section>

      {/* Awards/Recognition */}
      <section className="py-20 lg:py-28">
        <div className="max-w-5xl mx-auto px-4 sm:px-6 lg:px-8">
          <motion.div
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            className="text-center mb-12"
          >
            <Badge variant="cyan" className="mb-4">
              Recognition
            </Badge>
            <h2 className="text-3xl sm:text-4xl font-bold mb-4">
              Trusted & <span className="text-gradient">Certified</span>
            </h2>
          </motion.div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
            {[
              { icon: Shield, label: "HIPAA Compliant" },
              { icon: Award, label: "SOC 2 Type II" },
              { icon: Globe, label: "GDPR Ready" },
              { icon: TrendingUp, label: "Google Partner" },
            ].map((item, index) => (
              <motion.div
                key={index}
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ delay: index * 0.1 }}
              >
                <Card variant="glass" className="text-center py-8">
                  <CardContent>
                    <item.icon className="w-10 h-10 text-cyan mx-auto mb-3" />
                    <p className="font-medium text-sm">{item.label}</p>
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
              Ready to Join the{" "}
              <span className="text-gradient">ClarionLabs.AI Community</span>?
            </h2>
            <p className="text-foreground-muted mb-8 max-w-2xl mx-auto">
              Join over 100 behavioral health facilities using ClarionLabs.AI to
              transform their marketing analytics.
            </p>
            <div className="flex flex-col sm:flex-row items-center justify-center gap-4">
              <LinkButton href="/contact" variant="primary" size="lg" glow>
                Get Started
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
